# 本版音频样本与署名

本版含一份合成的句内中英混读录音和以下四段独立英文会议。原录音和转写在 `复杂文档/音频/`，相应的 `expected.md` 与 `expected.json` 保存参考转写、时间戳和说话人。

## 新留出会议

| 场次 | 原会议起止 | 参考说话人 | 参考重叠 |
| --- | --- | --- | --- |
| AMI EN2002a | 16–46 秒 | 4 | 13.21 秒 |
| AMI TS3003a | 14–44 秒 | 4 | 3.68 秒 |
| AMI ES2014d | 94–124 秒 | 3 | 8.35 秒 |
| NOTSOFAR-1 MTG_32040 | 106–136 秒 | 5 | 12.10 秒 |

四段均为英文真人多人会议，合计 120 秒。片段只按转写活动时间、说话人数和重叠区间选取。按 AMI 语料的全局参与者编号核对，三个新留出 AMI 场次之间，以及它们与首轮 AMI 场次之间的参与者无交集。NOTSOFAR 采用不同会议。转写使用上游参考，每段 JSON 另存说话人活动、重叠区间、截取位置和授权。标签相对当前音频从零计时。

## 来源与署名

- **AMI Meeting Corpus**。University of Edinburgh 与 AMI Consortium。EN2002a、TS3003a 使用 FluidInference 镜像在 `722d8891643e1e4dc62cfd0d198fa05a1646c3cc` 的 Mix-Headset 音频和官方 NXT 标注 1.6.2。ES2014d 使用 MS-Bench 在 `d014c77c407f39d0c362c051dc7a45228ff145dd` 的公开音频与时间线。摘取 30 秒，换算时间，ES2014d 从 MP3 转为 PCM。Jean Carletta 等，*The AMI Meeting Corpus: A Pre-announcement*。[原语料与 CC BY 4.0 许可](https://groups.inf.ed.ac.uk/ami/corpus/license.shtml) · [镜像](https://huggingface.co/datasets/FluidInference/ami-corpus-mirror) · [MS-Bench 固定提交](https://github.com/ASLP-lab/MS-Bench/tree/d014c77c407f39d0c362c051dc7a45228ff145dd)
- **NOTSOFAR-1**。Microsoft Research。MTG_32040 来自 Trelis 固定提交 `500809d7e9ae643d3cc945f6c91e7ed0693456bd` 的公开镜像。选取 30 秒音频并换算时间，避开转写人员标为未知的区间。许可为 CC BY 4.0。[原语料及许可](https://github.com/microsoft/NOTSOFAR1-Challenge/blob/main/DATA_LICENSE) · [镜像固定提交](https://huggingface.co/datasets/Trelis/tiron-eval-meetings/tree/500809d7e9ae643d3cc945f6c91e7ed0693456bd)
