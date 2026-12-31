# Colet Milk Maker — 卡伦特冲奶机 Home Assistant 集成（机智云）

把绑定在「卡伦特冲奶机」官方 App 的冲奶机通过机智云云端接入 Home Assistant。集成位于 `custom_components/colet_milk`，可单独打包成 zip 安装。

> 非官方集成。数据点和控制指令来自对官方 APK（`index.html`、`assets/widget/html` 等）的逆向分析，使用的是官方 App 同款机智云 HTTP 接口；厂商改动接口或固件后可能失效。

## 当前验证状态（2026-12-26）

| 项目 | 状态 |
| --- | --- |
| 官方 App 账号登录机智云（手机号 + 应用内固定初始密码 `123456`） | ✅ 对真实账号只读验证通过 |
| 读取真实设备列表、在线状态、最新数据点 | ✅ 通过：1 台「卡伦特冲奶机」在线，近实时上报 |
| 真实读数解码（固件代次、目标温度、奶量、配比、告警） | ✅ 与官方 App 逻辑一致；本机代次 2 → 48℃ |
| **对真实设备下发控制（设置温度/奶量、冲奶、温水、停止）** | ⚠️ **尚未实测**；仅从 App 逆向出写入报文并做了离线单测 |
| **在 Home Assistant 中安装并加载本集成** | ⚠️ **仍待完整实测**；已修复 HA 默认 TLS 无法与机智云握手的问题（见下方「TLS 兼容」），并用真实接口验证新会话可到达登录接口；未在真实 HA 实例中走完添加流程 |
| 小爱同学 / 米家语音控制 | ⚠️ **尚未实现、尚未验证**；见下文「语音控制」 |

## 它提供什么

每个配置条目对应一台冲奶机。实体 `unique_id` 以设备 DID 开头，显示名跟随设备别名（未设置时用产品名）。

| 平台 | 实体（翻译 key） | 说明 |
| --- | --- | --- |
| `select` | `temperature_level` | 选择目标水温。选项按固件代次生成，提交时把温度档转回 `TempLevel` 命令码。本机代次 2：45–55℃ 逐度可选，另有 60℃、70℃ |
| `sensor` | `water_temperature` | 目标水温（℃，只读）；由 `TempLevel` 按固件代次解码，附带原值属性 |
| `sensor` | `last_report` | 机智云记录的最后上报时间（时间戳） |
| `sensor` | `firmware_generation` | 诊断：推断出的固件代次（1–4），带原始 `errorCode` 属性 |
| `number` | `volume` | 奶量 `yield`，40–240 mL，步进 10 |
| `number` | `formula_concentration` | 配方浓度 `mixed`，9–39 g/100mL，步进 1 |
| `binary_sensor` | `brewing`、`heating`、`draining` | 分别对应 `Brew`、`hot`、`drain` 是否非零 |
| `binary_sensor` | `online` | 机智云报告的设备在线状态（离线时仍可用） |
| `binary_sensor` | `alert_*` | 6 个来自 App 文案的告警：`alert_temp_check`（水温异常）、`alert_bottle_place`（奶瓶放置异常）、`alert_box_place`（奶粉盒放置异常）、`alert_water_tank`（水箱无水）、`alert_mix`（搅拌仓放置异常）、`alert_cooling_water`（冷却水箱水位过低）。对应数据点为 1 时传感器为 ON |
| `button` | `start_brew` | 冲奶：发送 `{"Brew": true, "mixed": 当前值, "yield": 当前值}`（与 App 主按钮一致） |
| `button` | `stop_brew` | 停止：发送 `{"Brew": false}` |
| `button` | `warm_water` | 温水：发送 `{"hot": true, "yield": 当前值}`（对应 App `toHot()`） |
| `button` | `drain_water` | 排水：`{"drain": true}`。App 从未发送此值，默认不创建该实体（实验性） |

- 轮询：每 30 秒读取一次；控制成功后 1.5 秒补读一次。
- 设定回填：`yield`（奶量）、`mixed`（配比）、`TempLevel`（温度档）写入被机智云受理后，会立即回填到实体缓存并通知 HA，使紧接着的「冲奶」「温水」携带刚设置的值。机器上报相同值后视为已确认；若一直未确认，回填值最多保留 45 秒，到期后在后续轮询中回到云端上报值。`Brew`、`hot`、`drain` 等动作状态从不回填，只认机器上报。
- 控制失败会抛出中文 `HomeAssistantError`（如设备离线 9042、请求频繁 9041、参数无效 9025、授权失效 9004/9006），不会静默成功。
- **固件代次**不是从设备详情（真实设备 `mcu_soft_version` 为 `null`）读取，而是按 App 的逻辑从**空闲时的 `errorCode`** 推断：0→1 代、7→2 代、8→3 代、9→4 代；`errorCode=6` 是「冲奶完成」瞬态事件，会保留上次学到的代次。真实设备上报 `errorCode=7`，因此判定为 2 代，`TempLevel=11` → 48℃。

### 真实设备上一次只读结果（用于对照）

```
product_key: 7f65d22016714defb440e89fc3576042   （卡伦特冲奶机）
did 尾号: …******     MAC: 841fe8******
is_online: True       mcu_soft_version: None
updated_at: 1798254236（北京时间 2026-12-26 11:03:56）
errorCode=7  TempLevel=11  yield=180  mixed=13  Brew=0  hot=0  drain=0
Bottleplace=1  其余标志位=0（tempCheck、boxPlace、watertank、mix、iswater）
```

解读：设备在线待机；目标水温 48℃、奶量 180 mL、配比 13 g/100 mL；`Bottleplace=1` 表示奶瓶放置异常告警为 ON（可能只是当时没放奶瓶或没放到位）。`errorCode=7` 对 2 代机是空闲码，不是故障。

## 安装

要求 Home Assistant 2025.1 或更新版本（代码按 2025.1.4 的类型/接口编写；其他版本未验证）。无需额外 Python 依赖，也不需要 HACS。

### 方式一：zip 包（推荐给手动安装）

1. 把 `colet_milk-1.0.2.zip` 解压到 Home Assistant 配置目录（包含 `configuration.yaml` 的那个目录，HA OS 为 `/config`）。解压后应得到 `…/config/custom_components/colet_milk/manifest.json`。
2. 重启 Home Assistant。
3. 「设置 → 设备与服务 → 添加集成」，搜索 **Colet Milk Maker**。
4. 账号填写官方 App 登录的手机号；密码填 `123456`（见下方说明）；数据中心选「中国」。下一步会列出该账号下的卡伦特冲奶机，选中后完成。

### 方式二：直接复制目录

把仓库里的 `custom_components/colet_milk` 整个目录复制到 `<HA config>/custom_components/colet_milk`，然后重启并按上面第 3–4 步添加。

### 登录凭据说明

- 官方 App 的「验证码登录」流程是：用验证码调用 `registerUser({userName: 手机号, password: '123456', verifyCode: 验证码})`，随后始终用 `userLogin({userName: 手机号, password: '123456'})` 登录；已注册时的 9018 分支也是直接用 `123456` 登录。App 内没有修改密码或账号信息的入口，**因此 App 的短信验证码账号，其实际密码固定为 `123456`。**
- 集成只把账号密码保存到 Home Assistant 自己的配置条目存储中（`<config>/.storage/core.config_entries`，与其他集成一样为明文），并且只发送到机智云官方 API：默认 `https://api.gizwits.com`，可选美国/欧洲数据中心。登录令牌仅保存在内存。集成不内置 AppSecret 或产品 Secret，也不需要短信验证码。
- 登录后选择的设备只能来自预先在官方 App 中绑定到该账号的卡伦特冲奶机。DID 是唯一标识，同一台设备重复添加会被拒绝。

## 首次使用与安全提示

- **写控制尚未在真机上验证。** 请先在家里有人看守时测试，先尝试只改设置类数据点（如目标温度 48→47、奶量），在官方 App 中确认值同步后再测「温水」「冲奶」「停止」；第一次点击冲奶前确认水箱有水、奶粉盒、奶瓶和搅拌仓已按说明书装好。
- **复测“改了奶量却仍按旧量出奶”**：替换集成代码并重启 HA 后，先把奶量从旧值改成一个明显不同的值（例如 180→220）。写入被受理后 HA 里的奶量实体应立即显示 220；紧接着按「冲奶」，HA 应发送 `{"Brew": true, "mixed": 当前配比, "yield": 220}`。若机器仍按旧量执行，请保留当时的 HA 日志（设置 → 系统 → 日志，搜 `colet_milk`）反馈。
- 冲奶/温水是真实动作：集成按 App 逆向出的报文写入，但不会替你检查水量、奶粉是否配好或奶瓶是否到位；固件也可能忽略非法状态下的指令。勿用它在无人看管时启动机器。
- App 没有使用 `drain` 写入，本集成的排水按钮为实验性，默认不创建；如要尝试需手动启用禁用的实体。
- 如果设备离线、账号失效或云端报错，控制会失败并抛出异常；只读实体在设备离线时依然显示最后缓存值（在线传感器会变成 OFF）。

## 语音控制（小爱同学 / 米家）

尚未实现，也没有实测。本集成只负责让冲奶机出现在 Home Assistant 中。可能的路线：

- 把 HA 中本集成的实体通过 Home Assistant Cloud（Nabu Casa）、Google/Alexa 或 HomeKit Bridge 暴露；不涉及米家。
- 要用小爱同学控制，需要把 HA 实体桥接到小爱可识别的设备或场景（例如米家生态中的虚拟开关/网关、巴法云/MIoT 等第三方桥接，或 HA 的米家集成反向暴露），具体取决于家里小爱的型号与接入方式。这一层没有在本项目中实现或验证；在此之前不要把语音控制视为可用功能。
- 也可用 HA 自动化 / 脚本调用 `select.select_option`、`number.set_value`、`button.press` 或 `select` 等实体服务实现固定流程，再由任何能触发 HA 脚本的方式接入语音。

## 开发与验证

目录要点：

- `custom_components/colet_milk/api.py`：机智云 HTTP 客户端（登录、绑定列表、设备详情、最新数据、控制写入；自动重登一次、错误码映射）。
- `custom_components/colet_milk/coordinator.py`：30 秒轮询、固件代次学习、写入封装与错误文案。
- `custom_components/colet_milk/temperature.py`：4 个固件代次的温度命令表。
- `tests/test_colet_milk.py`：27 个离线单测（温度表往返、真实样本解码、冲奶完成瞬态不重置代次、写入与超时补读、回填/确认/过期保护、动作状态不回填、错误映射、TLS 1.2 上下文）。
- `tools/real_account_readonly.py`：交互式只读诊断脚本；登录真实账号，只调用绑定列表、设备详情、最新数据，**不会发送任何控制指令或短信**。
- `tools/` 下另有开发期用的探测脚本与数据点定义；可选的 `.venv/` 为本地测试环境，不需要复制到 HA。逆向分析用的 APK 解包素材与第三方参考仓库不随本仓库分发。

测试环境为 Windows、Python 3.12.15（uv）、Home Assistant 2025.1.4：

```powershell
# 离线单测（无需网络，不访问真实设备）
.venv\Scripts\python.exe -m pytest tests/test_colet_milk.py -q

# 可选：只读查询真实账号（交互输入手机号，密码可直接回车用 123456）
.venv\Scripts\python.exe tools\real_account_readonly.py
```

脚本在 Windows 上用 `aiohttp.ThreadedResolver()` 避开 `aiodns` 的 SelectorEventLoop 问题，并把 TLS 限制为 1.2 + `SECLEVEL=2`（uv 的 OpenSSL 3.5.9 与该云默认握手会失败）；证书校验保持开启。HA 运行时里的 TLS 行为尚未在真实 HA 实例上验证。

## 已知限制

- 非官方接口，无服务等级保证；厂商 App/服务器升级可能破坏兼容。
- 只支持 `product_key = 7f65d22016714defb440e89fc3576042`（卡伦特冲奶机），不支持其他机智云设备。
- 该型号固件版本 1–4 的温度档位映射来自 App 内置表；真实设备只确认了 2 代（空闲 `errorCode=7`）。4 代 App 表中 45℃ 与 44℃ 复用同一命令，按 App「首个匹配生效」规则只显示 44℃。
- 设定类数据点（`yield`/`mixed`/`TempLevel`）写入受理后会先乐观显示，最长 45 秒；回读一致才算确认，逾期回退到云端值。动作类状态（`Brew`/`hot`/`drain`）只认机器上报。写入后是否被设备接受仍以补读值和官方 App 为准。
- 真实 HA 实例已在 1.0.1（TLS 修复）中成功加载并识别设备；控制下发（尤其改奶量后立即冲奶）仍待真机复测，请留意「设置 → 系统 → 日志」里 `colet_milk` 相关报错并把日志反馈回来。
- **TLS 兼容**：`api.gizwits.com` 只接受旧式 TLS 1.2 CBC 加密套件（如 `AES128-SHA`），Python/OpenSSL 3.x 默认上下文会握手失败（`SSLV3_ALERT_HANDSHAKE_FAILURE`），在 HA 中添加集成时表现为「无法连接机智云」。集成现在自行创建专用会话（最高 TLS 1.2、`DEFAULT:@SECLEVEL=2`、保持证书与主机名校验），不使用 HA 共享会话；配置流程的连接失败原因也会写入 HA 日志。
