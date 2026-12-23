"""Local, timestamped speech transcription through Faster Whisper."""

from html import escape
from dataclasses import asdict
from difflib import SequenceMatcher
from pathlib import Path
import re
import unicodedata

import numpy as np

from .model import Block, Kind
from .speech_numbers import canonical_numbers, drops_number_evidence, find_numbers

RATE = 16000
PROFILES = ("baseline", "bilingual")
BILINGUAL_CONTEXT = ("The discussion uses labels, numbers and measurements. Preserve digits, decimal points, "
                     "leading zeroes, and plus or minus signs. 讨论可交替使用中文和 English，"
                     "保留编号、小数、前导零与正负号。")


def decoded_channels(path, *, stereo=False):
    import av

    resampler = av.AudioResampler(format="fltp", layout="stereo" if stereo else "mono", rate=RATE)
    arrays = []
    with av.open(str(path)) as container:
        if not container.streams.audio:
            raise ValueError("no decodable audio stream")
        channels = container.streams.audio[0].codec_context.channels
        for frame in container.decode(audio=0):
            arrays.extend(converted.to_ndarray() for converted in resampler.resample(frame))
        arrays.extend(converted.to_ndarray() for converted in resampler.resample(None))
    values = np.concatenate(arrays, axis=1) if arrays else np.empty((2 if stereo else 1, 0), np.float32)
    return values, channels


def stereo_tracks(left, right, rate=RATE):
    """Unmix two strong, stable pan positions. Other recordings use mono ASR."""
    stereo = np.stack([left, right])
    frame_samples = rate // 50
    count = stereo.shape[1] // frame_samples
    mono = stereo.mean(axis=0, dtype=np.float32)
    if count < 50:
        return [(None, mono)]
    frames = stereo[:, :count * frame_samples].reshape(2, count, frame_samples)
    rms = np.sqrt(np.mean(frames ** 2, axis=2))
    energy = np.hypot(*rms)
    correlation = np.mean(frames[0] * frames[1], axis=1) / np.maximum(rms[0] * rms[1], 1e-8)
    speech = (energy > max(float(np.percentile(energy, 18)) * 2.6, 0.009)) & (correlation > 0.72)
    positions = np.arctan2(rms[1, speech], rms[0, speech])
    if len(positions) < 30:
        return [(None, mono)]
    lower, upper = np.quantile(positions, [0.19, 0.81])
    if upper - lower < 0.30:
        return [(None, mono)]
    # Percentiles alone can misinterpret a stereo pan sweep as separate sources.
    bins = np.linspace(0, np.pi / 2, 49)
    histogram, _ = np.histogram(positions, bins)
    winners = []
    for mask in (bins[:-1] <= lower + 0.12, bins[:-1] >= upper - 0.12):
        index = np.argmax(np.where(mask, histogram, -1))
        center = (bins[index] + bins[index + 1]) / 2
        nearby = positions[np.abs(positions - center) <= 0.055]
        if len(nearby) < max(10, len(positions) * 0.12):
            return [(None, mono)]
        winners.append(float(np.median(nearby)))
    if winners[1] - winners[0] < 0.30:
        return [(None, mono)]
    mixing = np.array([np.cos(winners), np.sin(winners)], dtype=np.float32)
    tracks = np.clip(np.linalg.solve(mixing, stereo), -1, 1)
    return [("L", tracks[0]), ("R", tracks[1])]


def clock_label(seconds):
    m, s = divmod(seconds, 60)
    return f"{int(m):02}:{s:06.3f}"


def diarize(waveform, models, workers):
    try:
        import sherpa_onnx as sherpa
    except ImportError as exc:
        raise ImportError("speaker activity requires requirements-diarization.txt") from exc
    folder = Path(models)
    segmentation = folder / "segmentation.onnx"
    embedding = folder / "embedding.onnx"
    if not segmentation.is_file() or not embedding.is_file():
        raise ValueError("diarization directory must contain segmentation.onnx and embedding.onnx")
    config = sherpa.OfflineSpeakerDiarizationConfig(
        segmentation=sherpa.OfflineSpeakerSegmentationModelConfig(
            pyannote=sherpa.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(segmentation)),
            num_threads=workers),
        embedding=sherpa.SpeakerEmbeddingExtractorConfig(model=str(embedding), num_threads=workers),
        clustering=sherpa.FastClusteringConfig(num_clusters=-1, threshold=0.5),
        min_duration_on=0.3, min_duration_off=0.5,
    )
    detector = sherpa.OfflineSpeakerDiarization(config)
    if detector.sample_rate != RATE:
        raise ValueError(f"unexpected speaker model sampling rate {detector.sample_rate}")
    length = len(waveform) / RATE
    return [{"start": max(0.0, float(span.start)), "end": min(length, float(span.end)),
             "speaker": f"S{int(span.speaker) + 1}"}
            for span in detector.process(waveform).sort_by_start_time() if span.end > span.start]


def decode_clip(recognizer, samples, language, profile):
    options = {"language": language, "beam_size": 5, "multilingual": language is None,
               "word_timestamps": True, "condition_on_previous_text": False}

    def hypothesis(**extra):
        predicted, info = recognizer.transcribe(samples, **options, **extra)
        segments = [segment for segment in predicted if segment.text.strip()]
        return segments, info, " ".join(segment.text.strip() for segment in segments)

    if profile == "baseline" or language not in {None, "zh", "en"}:
        segments, info, _ = hypothesis()
        return segments, info, False
    segments, info, text = hypothesis(initial_prompt=BILINGUAL_CONTEXT)
    if copies_prompt(text, BILINGUAL_CONTEXT):
        bare, bare_info, _ = hypothesis()
        return bare, bare_info, False
    has_chinese = bool(re.search(r"[\u3400-\u9fff]", text))
    has_english = bool(re.search(r"[a-zA-Z]{2,}", text))
    if not segments or not has_chinese or (has_chinese and has_english) or find_numbers(text):
        bare, bare_info, raw = hypothesis()
        equal_numbers = [n.value for n in find_numbers(raw)] == [n.value for n in find_numbers(text)]
        if bare and (not segments or not has_chinese or drops_number_evidence(raw, text)
                     or (not has_english and equal_numbers)):
            return bare, bare_info, False
    return segments, info, True


def copies_prompt(text, context):
    def unformatted(value):
        return "".join(char for char in unicodedata.normalize("NFKC", value).casefold() if char.isalnum())

    observed, prompt = unformatted(text), unformatted(context)
    if not observed:
        return False
    longest = SequenceMatcher(a=prompt, b=observed, autojunk=False).find_longest_match()
    return longest.size >= 18 and (longest.size / len(observed) >= .2 or longest.size >= 36)


def parse_audio(path, doc, *, model="small", language=None, workers=4,
                profile="bilingual", diarization_models=None):
    try:
        import av
        import faster_whisper
        from faster_whisper import WhisperModel
        from faster_whisper.vad import get_speech_timestamps
    except ImportError as exc:
        raise ImportError("audio requires requirements-audio.txt") from exc

    try:
        values, channels = decoded_channels(path, stereo=True)
    except av.FFmpegError as exc:
        raise ValueError(f"unable to decode audio: {exc}") from exc
    tracks = stereo_tracks(*values) if channels == 2 else [(None, values.mean(axis=0))]
    input_audio = tracks[0][1]
    duration = len(input_audio) / RATE
    root = doc.add(Block("audio", Kind.DOCUMENT, {"time": [0, duration]}, path.stem))
    separated = len(tracks) > 1
    doc.metadata.update(format="Audio", duration=duration, sample_rate=RATE, source_channels=channels,
                        engine="faster-whisper", engine_version=faster_whisper.__version__,
                        model=str(model), speakers="stable_stereo_pan" if separated else None)
    if not duration:
        doc.order(root, [])
        return
    if profile not in PROFILES:
        raise ValueError(f"unknown audio profile {profile}")
    activity = []
    if profile == "bilingual" and diarization_models and not separated:
        activity = diarize(input_audio, diarization_models, workers)
        doc.metadata.update(speakers="sherpa_onnx_diarization", speaker_activity=activity)
    doc.metadata["profile"] = profile
    recognizer = WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=workers)
    results = []
    for speaker, waveform in tracks:
        clips = get_speech_timestamps(waveform, sampling_rate=RATE, min_silence_duration_ms=650,
                                      min_speech_duration_ms=140, max_speech_duration_s=28, speech_pad_ms=120)
        for clip in clips:
            offset = clip["start"] / RATE
            end = clip["end"] / RATE
            segments, info, contextual = decode_clip(recognizer, waveform[clip["start"]:clip["end"]], language, profile)
            if not segments:
                doc.warn("speech_without_transcript", time=[offset, end], speaker=speaker)
                continue
            text = " ".join(segment.text.strip() for segment in segments)
            words = [{"text": word.word, "time": [offset + word.start, min(end, offset + word.end)],
                      "probability": word.probability}
                     for segment in segments for word in (segment.words or [])]
            if separated and words:
                # Compressed stereo can leak quieter speech across sources before
                # the first aligned word and extend the detected interval.
                offset = max(offset, words[0]["time"][0] - .28)
                end = max(offset, min(end, words[-1]["time"][1] + .28))
            results.append((offset, end, speaker, text, words, info, contextual))
    blocks = []
    for i, (start, stop, speaker, text, words, info, contextual) in enumerate(sorted(
        results, key=lambda item: (item[0], item[1], item[2] or "")
    ), 1):
        if activity and not speaker:
            covered = [(min(stop, span["end"]) - max(start, span["start"]), span["speaker"])
                       for span in activity]
            overlap, likely_speaker = max(covered, default=(0, None))
            speaker = likely_speaker if overlap > 0.1 else None
        raw_text = text
        numbers = []
        if profile == "bilingual":
            text, numbers = canonical_numbers(text)
        speaker_label = f" · {speaker}" if speaker else ""
        markdown = f"**{clock_label(start)}–{clock_label(stop)}{speaker_label}**  \n{escape(text)}"
        source = {"time": [start, stop], "speaker": speaker}
        data = {"markdown": markdown, "language": info.language,
                "language_probability": info.language_probability, "words": words,
                "raw_text": raw_text, "numbers": [asdict(item) for item in numbers],
                "contextual_decode": contextual}
        blocks.append(doc.add(Block(f"speech-{i}", Kind.TRANSCRIPT, source, text, data), root))
    doc.order(root, blocks)
