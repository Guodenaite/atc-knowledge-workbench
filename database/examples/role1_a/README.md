# 1 号 A 阶段条款对接样例

快照 `atc-role1-a-v1` 来自《一号工作A-条款示例.xlsx》。包含两份法规、五条条款、五个证据编号和表中五条有方向的主题关联。资料类型为 `sample`。

[SQLite 样例库](catalog.sqlite3) · [v1 导入资料包](source-bundle.json) · [接口定义](../../contracts/openapi.json)

## 证据编号表

| 证据编号 | 所属版本 | 条款 | 工作表原文与定位 |
| --- | --- | --- | --- |
| `KGZ-2022-004-001` | `KGZ-2022` | 第四条 | `Sheet1!D6:E6` |
| `KGZ-2022-005-001` | `KGZ-2022` | 第五条 | `Sheet1!D7:E7` |
| `KGZ-2022-006-001` | `KGZ-2022` | 第六条 | `Sheet1!D8:E8` |
| `MHL-2025-086-001` | `MHL-2025` | 第八十六条 | `Sheet1!D9:E9` |
| `MHL-2025-262-001` | `MHL-2025` | 第二百六十二条 | `Sheet1!D10:E10` |

按原表保留证据编号。`clause_id` 取证据编号去掉末尾证据序号，例如 `KGZ-2022-006`。`version_id` 沿用资料 ID，`document_id` 取文件缩写，便于同一文件以后追加版本。条文原字串、章节定位和对象、条件、例外列按表存入。对象、条件和例外是工作表标注，法规依据以对应的原文为准。 `Sheet1!A2:J3`、`Sheet1!A6:I10`、`Sheet1!A12:A15`

逐条核对了两家官方页面的条文，除排版空白外与表中正文一致。民航法的回查链接采用已核对的民航局同版页面，原表所列人大链接保留在此供追溯。空管规则修正版的生效日期取表中所列修正决定施行日期。  [民航局同版正文](https://www.caac.gov.cn/XXGK/XXGK/FLFG/202512/t20251227_229597.html) · [工作表所列人大链接](http://www.npc.gov.cn/npc/c2/c30834/202512/t20251227_450737.html) · [交通运输部规则正文](https://xxgk.mot.gov.cn/2020/gz/202303/t20230329_3783866.html) · [修正决定](https://xxgk.mot.gov.cn/2020/jigou/fgs/202303/t20230329_3783882.html)

工作表列出的关系按方向保留，类型统一为「主题关联」。每条关系带起点和终点的证据编号，供调用方分别回查。本例确认的是两端条款的主题联系。原表的核查人和核查日期为空，`checked_on` 保留为 `null`。

## 复跑

在接口包根目录运行以下命令，复跑脚本固定快照及其内容摘要。

```powershell
python -B -m examples.role1_a.replay
```

同一查询「空管规则 区域管制服务」在两种模式下都以第六条为首条证据。文本模式只命中第六条，结构化模式通过文件别名额外返回第四、第五条。脚本也会检查施行日期的版本和原文，并沿第五条的关系回查第六条和第八十六条。

使用以下命令启动本机 HTTP，无需再次导入样例库。接口基路径为 `/v1/snapshots/atc-role1-a-v1`。

```powershell
python -B -m atc_kb serve --db examples/role1_a/catalog.sqlite3
```

通过资料包重建时，可指定另一个 SQLite 文件。

```powershell
python -B -m atc_kb import examples/role1_a/source-bundle.json --db role1-a-rebuilt.sqlite3
python -B -m examples.role1_a.replay --db role1-a-rebuilt.sqlite3
```

源工作簿 SHA-256 为 `365487ba8bd3339b48c00ffc866d9c5838b64c4c2ee5f7277175fa287adbffd3`。

快照内容 SHA-256 为 `35ca1d81e6ca63ef16f6ff05bb2086ba770abbe108f2ab12671bbaa60b2b8249`。
