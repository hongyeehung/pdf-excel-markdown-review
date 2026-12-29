# 双路测量站换型后重新验证

主单 `VF-VD-280903-04`。交接台账保留前一班参数。有效值须按签发修订、适用批次和当班签核共同确认。 此记录含运行手册、终端摘录和复签证据。

核对路线
--------

> 先读 [回放][tail]，再对照 [批准联][approval]。
>
> 右栏记录早班复验。

## 现场处置

> [!IMPORTANT]
> 冻结状态跟随当班有效修订。
>
> > 校验截图需先核对批次，再写现场读数。
>
> - [ ] 请先核对临时量具
> - [x] 旧版已归档
>   记录保留两条签核轨迹。

1. 关闭返工窗口前，登记现场初检源。
   - [x] 现场接收，冻结两处工位。
     1. 对照回连记录，再验证版本。
     2. 手工捕获码保留前导零。

        > 暂停阶段的复测不进入放行数。
2. 复签前对照 `R09`，以 [现场批准联][approval] 为准。

| 工位 | 终端原串 | 状态 |
| :--- | :---: | ---: |
| A-04 | `left\|right` | ~~已放行~~ 冻结 |
| A-07 | open\|close | 待批 |
| A-09 | `007` | 待复采[^timing] |

## 复核记录

<table>
<caption>复签和证据矩阵</caption>
<thead>
<tr><th rowspan="3">工位</th><th colspan="4">复核项目</th></tr>
<tr><th colspan="2">记录差异</th><th colspan="2">有效依据</th></tr>
<tr><th>旧值</th><th>处置</th><th>修订</th><th>签核</th></tr>
</thead>
<tbody>
<tr><th rowspan="2" colspan="2">A-04 返工件</th><td rowspan="2">复测</td><td>R07</td><td>失效</td></tr>
<tr><td>R09</td><td><table><tr><th>先核批次</th><td>后核值</td></tr></table></td></tr>
<tr><td>A-07</td><td colspan="4">进入第二道签核。记录“空值”与“空串”。</td></tr>
</tbody>
</table>

<details>
<summary>操作回执和原始导入</summary>

这份记录只在现场复核时展开。

<details>
<summary>旧版回执</summary>

> 历史回执中曾登记为 `R07`。

</details>

请复查以下字面量中的井号和引用。

</details>

~~~~~text
# 演练中的伪标题
[fake]: ./unissued.png
---
··· 嵌套的终端转存 ···
````md
## 仍处在围栏内
![伪图](ghost.png)
| 工位 | 回读 |
| --- | --- |
"quoted text"  <% literal %>  ${run_id}
````
~~~~~

~~~yaml
mapping: {old: "007", new: ""}
line: |
  ```xyz
  ## 仍是字面量
~~~

## 复核记录

有效签核以证据 E10 为准。换型期间按批次与班次双重锁定。 排版保持两行。  
二次核对结果见下图。

![E02 纸质签核][capture]

图 E02 对应 批次隔离。凭证号及正负号见图，正文保留图号。

![E10 仪器读数](<附件/E10 仪器读数.png> "复签原件")

图 E10 对应 温循抽验。凭证号及正负号见图，正文保留图号。

<figure><img src="附件/E15 终端回放.png" alt="E15 终端回放"><figcaption>E15 终端回放 · 手工读回</figcaption></figure>

图 E15 对应 返工复测。凭证号及正负号见图，正文保留图号。

![E18 终端回放][tail]

图 E18 对应 关闭签核。凭证号及正负号见图，正文保留图号。

{% if needs_station_review %}

需要额外复核的工位，请带上 [原始记录][approval] 的校验页。

{% endif %}

[capture]: <附件/E02 纸质签核.png> "采样图片"
[approval]: <附件/E10 仪器读数.png> "批准联"
[tail]: <附件/E18 终端回放.png> "回放截图"
[^timing]: 复采需等线路复位。

    第二段脚注记录拆分批次。

    - 第一班只看隔离数。
    - 第二班核对签核时间。
