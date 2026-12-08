# 社区口述史馆试听服务

馆务台接收访谈采样和采录单，供校样员预听、签核，发行员把已审编排上架。讲解员凭原号领取或复领片段。编辑撤卷后可停用无其他依赖的原库，接班员可查阅本班实际交付与结班时仍可领的卷。

## 运行

使用 Python 3.11 标准库。项目根目录下运行控制台提供的完整回归入口：

```sh
python3 -B check_project.py
```

工作日演示会在临时目录建两份 SQLite 库，在本机临时端口启动两个 HTTP 服务，执行实际请求并核对业务结果：

```sh
python3 -B -m tests.test_workday
```

手工运行时准备一个可写工作目录，分别在两个终端执行。两个库文件须不同：

```sh
python3 -B -m release.service --db ./hall.sqlite --port 8765 --listening http://127.0.0.1:8766
python3 -B -m listening.service --db ./listening.sqlite --port 8766 --hall http://127.0.0.1:8765
```

## 请求约定

下表路径均用 `POST` 和 UTF-8 JSON 对象，包括只读查询。馆务默认端口 8765，试听默认端口 8766。成功 200，待核 202，缺件或未知号 404，非法值 400，状态、原号或参数冲突 409，服务暂时不可用 503。错误对象含 `error`，业务错误另含 `message`。撤卷待核对象含 `state: pending` 及空 `conclusion`。各标识使用非空字符串。

原录以 `recording_id, version` 固定。同版本同样本可重投，异内容拒绝。空数组可登记。样本仅接受 JSON 整数，保留原顺序与精度。片段引用含 `recording_id, version, clip_id`，出处另外包含 `start, stop`。位置从 0 开始，区间左闭右开，满足 `0 <= start < stop <= 采样总数`。具名片段可重叠。同卷内片段号唯一。实际试听字节采用紧凑的 UTF-8 JSON 整数数组，经 Base64 放入 `audio_base64`。对 [11,22,33] 取 [1,3) 得 `[22,33]`，在 HTTP 中为 `WzIyLDMzXQ==`。

### 馆务台

| 路径 | JSON 字段 | 结果 |
| --- | --- | --- |
| `/v1/initialize` | `{}` | 读取 `samples/workday.json`，按业务键补齐。返回 `added` 和 `blocked`，保留已有内容与校样头，不会生成审核、公开卷或实交。 |
| `/v1/recording/put` | `recording_id, version, samples` | 固定版本元数据。 |
| `/v1/recording/versions` | `recording_id` | 固定版本与长度列表。 |
| `/v1/recording/samples` | `recording_id, version` | 原库在线时的原采样。 |
| `/v1/clip/register` | `recording_id, version, clip_id, start, stop` | 固定片段出处。 |
| `/v1/clip/preview` | 片段引用 | 样本、字节和出处。 |
| `/v1/proof/save` | `proof_id, revision, clips` | 新建编排，`clips` 为有序片段引用数组。 |
| `/v1/proof/revise` | `proof_id, previous, revision, clips` | 从当前修订 `previous` 另建待审修订。 |
| `/v1/proof/current` | `proof_id` | 当前修订的完整试听、依据与审核状态。 |
| `/v1/proof/preview` | `proof_id, revision` | 指定修订试听及 `basis`。 |
| `/v1/review/submit` | `proof_id, revision, basis, decision` | 用当前试听所返回的 `basis` 签 `approved` 或 `rejected`。 |
| `/v1/review/result` | `proof_id, revision` | 已持久化的审核结果，可查询旧修订。 |
| `/v1/edition/publish` | `edition_id, proof_id, revision`，可选 `basis` | 使用确切的通过结论冻结卷内容；传入的依据也必须匹配。 |
| `/v1/edition/read` | `edition_id` | 发行依据、固定片段与状态。 |
| `/v1/edition/available` | `{}` | 当前可供首次领取的卷摘要。 |
| `/v1/withdraw` | `edition_id, withdrawal_id` | 发起或重投；核回对应的试听侧保全和关闭事实后返回 `withdrawn`。 |
| `/v1/withdrawal` | `edition_id, withdrawal_id` | 查馆务台已持久化的撤卷结果；该查询不推进办件。 |
| `/v1/source/retire` | `edition_id, withdrawal_id` | 已撤后逐个停用关联原库；仍被在用或待核卷占用的原库保持在线，列出占用卷。 |
| `/v1/source/state` | `recording_id` | `online` 或 `offline`。 |
| `/v1/shift/open` | `shift_id` | 用试听台当前已提交水位作为本班实交范围的开区间下界。 |
| `/v1/shift/read` | `shift_id` | 班次范围与交接号。 |
| `/v1/handover/seal` | `shift_id, handover_id` | 固定本班范围、按实交序排列的已交事实、结班采集到的可领卷。未采到事实返回待核。 |
| `/v1/handover/read` | `shift_id, handover_id` | 复领原封存件。 |

### 试听台

| 路径 | JSON 字段 | 结果 |
| --- | --- | --- |
| `/v1/listen` | `request_id, edition_id, clip_id` | 首次正式交付，或按原号同参复领。改参冲突。已撤的卷拒绝新领。 |
| `/v1/receipt` | `request_id` | 返回实际交付的 `audio_base64`、`provenance`、`receipt.id` 和 `receipt.sequence`，并附原请求身份。未交付返回 404。 |

首次交付在试听库提交时成立。源片段取得、排队和回包分别发生在提交之外。原执兑现与原库是否停用无关。撤卷及停源都可按原号重投。多个版本按同一录音号共享原库可用性，停源只改变采样可用状态，保留版本与出处。馆务台通过本机内部 HTTP 获取试听侧关闭、实交水位及有序范围；试听台通过馆务台内部 HTTP 获取固定卷片段。服务供单机本地使用。

## 手工走完工作日

1. 向馆务台执行初始化，登记样例原录、片段和两份待审校样。R1/v1 的 A 对应 [1,3)，B 对应 [0,2)，R2/v1 的 C 对应 [0,2)。也可以通过原录与片段入口手工导入。
2. 预听 `P1/r1`，核对 A、B 顺序和出处。用返回的 `basis` 提交 `approved`，发行 `E1`。同样审核 `P2/r1` 并发行 `E2`。
3. 在馆务台开班 `S1`。用 `guide-a, E1, A` 请求试听台。保存原首执，重复发送同参并比较完整响应。
4. 在馆务台以 `W1` 撤 `E1`。收到 `withdrawn` 后停用 R1。若处于 `pending`，按原号重投撤卷，其他卷仍可试听。
5. 在同一试听 SQLite 文件上重开试听台。用 `guide-a` 取原件。用新号领取 E1 的 B 应失败。用 `guide-c` 领取 E2 的 C 应成功。
6. 封存 `S1/H1`，实交按顺序是 A、C，可领卷只有 E2。凭 `S1/H1` 复领封存件。

完整套件还覆盖固定旧版本、重叠和非法区间、重排及未通过审核、样例依赖冲突、原号并发重投、空班与采集失败、共享录音多版本的停源资格、独立库冷重开，以及撤卷结论被扣留时继续办理其他卷。
