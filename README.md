# Daweiba 3DHome · 聚龙湾家庭沙盘

聚龙湾 A1 镜像户型的交互式 3D 沙盘。可以在不同房间查看智能家居、预览生活场景、试摆家具，并在同一页面查看家庭网络与存储。

[**公网演示**](https://118.196.107.182:1286/?style=studio&time=night) · [快速开始](#快速开始) · [项目进度](#项目进度) · [未完成与待办](#未完成与待办) · [接手指南](#智能体接手指南) · [配置实户](#实户接入) · [v0.4.4](CHANGELOG.md) · [更新记录](CHANGELOG.md)

![Daweiba 3DHome 夜景实拍。顶部是沙盘工具栏，中央是可旋转的镜像户型，左侧显示网络、家庭存储和运行日志，右侧是房间控制。](00-docs/01-验收/家庭运行监测.png)

> [!NOTE]
> 离线克隆后直接运行 `server.py --open` 可体验免登录演示家庭（含 **9 个空间、16 个模拟设备槽位和 4 个生活场景**）。4070 实户主机的本机、家庭内网、Tailscale 与公网入口已统一切换为 `--mijia --auth-file` 实户服务，启用入户密码鉴权与独立车况推送令牌。

[装修试摆](https://118.196.107.182:1286/?mode=renovation&style=studio) · [爆炸视图](https://118.196.107.182:1286/?view=exploded&style=studio&time=night) · [白模日景](https://118.196.107.182:1286/?style=clay&time=day) · [精装雨夜](https://118.196.107.182:1286/?style=studio&time=night&weather=rain) · [冬夜飘雪](https://118.196.107.182:1286/?style=studio&time=night&weather=snow) · [赛博监测](https://118.196.107.182:1286/?theme=cyber&monitor=open&style=studio&time=night)

## 项目进度

当前代码基线为 **v0.4.4**（服务入口 [server.py](server.py)）。主线已完成 **3D 镜像沙盘与双风格渲染、装修量尺试摆、家庭网络/存储/天气监测、米家直连、小鹏 P7 车家联动与安卓桥接、统一入户鉴权及限时临时密码**；4070 主机已通过单实例统一服务常驻运行，当前处于「实户现场校核 + 二期功能待排期」阶段。

### 已完成模块

| 领域 | 已实现能力与主要文件 | 当前状态 |
| --- | --- | --- |
| **3D 沙盘与视觉表现** | 基于 [聚龙湾-A1-边户.png](聚龙湾-A1-边户.png) 左右镜像建模（[web/plan.js](web/plan.js)、[web/model.js](web/model.js)），支持白模/精装双材质与独立烘焙地面、三渲二实时描边（[web/ink.js](web/ink.js)）、日景/夜景分房间受光（[web/room-lights.js](web/room-lights.js)）、爆炸三层视图（[web/assembly.js](web/assembly.js)）、定角/连续巡转（[web/turntable.js](web/turntable.js)）、漫游暹罗猫（[web/cat.js](web/cat.js)）、经典/赛博双主题、净览模式及无 WebGL 二维图纸回退（[web/drawings.js](web/drawings.js)） | 已交付验收（`v0.1.0`–`v0.3.0`）；墙高与部分家具为估算值，待现场复尺 |
| **装修量尺与试摆** | 三维/平面/立面尺寸标注、九空间尺寸与面积查表、自定义长方体试摆、原家具缩放/旋转/复制/删除/撤销、碰撞越界提示、浏览器命名预设与 JSON 导入导出（[web/renovation.js](web/renovation.js)、[web/ren-plan.js](web/ren-plan.js)、[web/ren-dimensions.js](web/ren-dimensions.js)） | 已交付验收（`v0.1.0`） |
| **智能家居控制与场景** | 演示家庭（`local/demo.sqlite3`，9 空间 / 16 槽位 / 4 场景）、Home Assistant 适配器（`--live`，[home.py](home.py)）与米家云端直连适配器（`--mijia`，[mijia.py](mijia.py)、[tools/mijia_setup.py](tools/mijia_setup.py)）；支持设备目录同步、全属性面板、3D 赛博设备标签与自定义锚点（`/api/mijia/pin`）、场景预检与逐项回执 | 演示与米家直连均已打通（`v0.3.0`）；现场点位与新增设备持续按需补录 |
| **家庭运行监测与天气** | 左侧运行监测（[monitor.py](monitor.py)、[web/monitor.js](web/monitor.js)）：WAN 上下行波形、终端占比环图、NAS 分卷与 USB 外接盘容量告警（85%/80%）、面板往返时延、事件滚动日志；支持米家路由器直采（`mijia.py`）与群晖 DSM 独立采集（[synology.py](synology.py)）；滨海新区 Open-Meteo 天气与雨雪粒子/湿面倒影及国务院放假/农历倒计时（[outdoor.py](outdoor.py)、[web/outdoor.js](web/outdoor.js)） | 路由器与群晖 DS220j 已实户接入，天气与节日已上线；威联通 NAS 待实机接入 |
| **小鹏新 P7 车家联动** | 入户侧 1:1 星瀚绿 E29 语义模型（已同步 v0.5.5 车身与白色十字轮毂，[web/vehicle-3d.js](web/vehicle-3d.js)、[tools/export_p7_asset.py](tools/export_p7_asset.py)）；车况中转槽位与对表（[vehicle.py](vehicle.py)，`/api/vehicle*`，作用域令牌 `X-Vehicle-Token`，防倒退与去重）；零依赖安卓桥接 App「小鹏信息桥接」（[android-bridge/](android-bridge/)，`v0.1.1`） | 已在真机与 3D 沙盘打通（`v0.4.0`–`v0.4.3`）；长期副账号旧机常驻待落位 |
| **统一鉴权与多入口部署** | PBKDF2-SHA256 主入户密码、HMAC 会话 Cookie、防爆破锁定及限时临时密码与文件热加载（[auth.py](auth.py)、`v0.4.4`）；4070 单实例计划任务 `Julongwan-Home-Panel`（[ops/Install-WindowsUnified.ps1](ops/Install-WindowsUnified.ps1)）同时承载本机、家庭内网、Tailscale 与火山云 Caddy 公网入口（[ops/public/](ops/public/)） | 已部署运行（`v0.3.0` / `v0.4.4`） |

## 未完成与待办

未完成事项分为「实户现场校准与接入缺口」和「二/三期功能扩展」，详细验收口径见 [当前版本计划](00-docs/00-PRD/02-当前版本计划.md) 与 [全屋设备与家庭状态沙盘 PRD](00-docs/00-PRD/03-全屋设备与家庭状态沙盘PRD.md)。

### 实户接入与现场核量

- [ ] **户型层高、门窗与点位现场核量**：当前模型墙高暂按 2.70 m、门高按 2.10 m 估算，家具及设备高度为示意值；现场复测后需校准 [web/plan.js](web/plan.js) 并重跑地面烘焙。
- [ ] **威联通（QNAP）NAS 实机接入**：目前仅完成群晖 DSM 接入（[synology.py](synology.py)）；待确认威联通型号与系统版本（QTS / QuTS），通过 HA QNAP 集成、只读 SNMP 或专用采集器补齐存储卷与盘位健康监测。
- [ ] **小鹏信息桥接长期常驻**：已完成主机端联调；按计划迁至「分享副账号 + 闲置安卓旧机常驻供电」，并长期观察实车对表与自动上报稳定性。
- [ ] **Home Assistant（`--live`）本地实体补齐（按需）**：若后续需将非米家生态（如跨品牌传感器、UPS、播放器）统一经 HA 接入，再补全 `local/entities.json` 与 `local/monitor.json`。

### 二 / 三期功能规划

- [ ] **图形化设备绑定与点位拖拽**：支持在界面内从实户设备列表选择实体、指定房间并在俯视图直接拖拽调整三维落点。
- [ ] **自定义生活场景**：当前固定为回家、离家、观影、晚安 4 组场景，后续支持家庭成员自建、编辑和重排场景步骤。
- [ ] **家庭提醒与双机备份 / UPS 看板**：包括阳台开窗+降雨收衣提醒、离家未关窗灯提醒、群晖/威联通跨机备份状态看板、UPS 供电与分路耗电统计。
- [ ] **更多设备与家庭墙屏**：扫地机与影音播放器联动、门窗/漏水/人体传感器历史曲线、Zigbee2MQTT / Matter 扩展，以及常驻墙屏平板专用认证与交互适配。

## 快速开始

需要 **Python 3.10 或更高版本**和现代浏览器。应用使用 Python 标准库，Three.js 和贴图随仓库分发。克隆完成后即可离线运行演示。

```bash
git clone https://github.com/zgzzmnbx/Daweiba-3DHome.git
cd Daweiba-3DHome
```

| 系统 | 在项目目录启动 |
| --- | --- |
| Windows | 双击 `启动聚龙湾控制台.bat`，或运行 `py -3 server.py --open` |
| macOS / Linux | 运行 `python3 server.py --open` |

浏览器会打开本机控制台。默认端口为 `8765`，已被占用时可加 `--port 8766`。演示状态保存在 `local/demo.sqlite3`，按 Ctrl+C 可停止服务。[打开本机沙盘](http://127.0.0.1:8765/)

## 试试这些操作

顶部工具栏集中了视图、房间与设备控制、材质、镜头、夜景、主题和装修。指向图标可以查看名称。窄屏点顶部的 **…** 展开更多工具。

| 在沙盘上 | 可以看到什么 |
| --- | --- |
| 在 **装修模式** 旁切换 **经典主题 / 赛博主题** | 默认沿用房间控制卡片的灰黑配色。赛博主题采用青蓝配色，两侧卡片和图表同步换色。浏览器记住选择，可和白模、精装、日景、夜景自由组合。 |
| 切换 **白模 / 精装**，再点 **夜景** | 同一机位对照白色体块与室内材质。夜景里能看到各房间的灯光和外窗暖光，雨天可在湿面展台看到倒影。 |
| 选择 **爆炸**，拖动 **分层间距** | 地坪底座、家具陈设、墙体门窗依次展开。仍可点房间和设备。点 **立体** 回到展开前的机位。[分层实拍](00-docs/01-验收/A1-爆炸视图.png) |
| 左键拖动旋转，右键拖动平移，滚轮缩放 | 立体和爆炸视图都支持定角巡转。静置 8 秒后绕当前中心转 45°，停留 3.5 秒再转下一档，鼠标一动就停。触屏单指旋转、双指平移或捏合缩放。 |
| 点客厅，再点 **特写** | 镜头移近房间。桌面在右侧卡片调设备，手机从底部展开。也可从设备清单搜索，再点定位。 |
| 打开 **快捷场景 → 观影** | 先预览两项动作。执行后，客厅主灯调到 15%，窗帘合拢。回家、离家和晚安也能逐项查看执行结果。 |
| 切换 **俯视 / 实户图 / 原图** | 实户与原图左右镜像。实户俯视时入户和阳台在右、主卧在左。浏览器无法使用 WebGL 时，仍可从二维户型图进入房间。 |

顶部的 **净览沙盘** 可以收起悬浮卡片，窄屏可从 **…** 找到它。[实户尺寸图](00-docs/01-验收/A1-实户镜像.svg)

## 装修模式

在顶部工具栏点尺子图标进入 **装修模式**，窄屏先点 **…**。也可以使用 [公网装修入口](https://118.196.107.182:1286/?mode=renovation&style=studio) 或 [家庭内网装修入口](http://192.168.31.102:1286/?mode=renovation&style=studio)。

[查看尺寸平面与立面实拍](00-docs/01-验收/A1-装修尺寸平面.png)

- **量尺寸。** 点选物件，三维框旁用尺寸线标出长、宽、高。切到 **尺寸平面** 看长、宽的引出线和斜刻度，右侧 **长高立面** 标出高度。**全屋尺寸** 可以查九个空间的包络和面积，点房间看分段边长及估算墙高，也可查门窗洞和固定构件。房间尺寸来自户型图标定，原家具与固定构件为模型估算。
- **试摆。** 添加物件后拖动滑杆或输入厘米数，直接在平面或三维里拖动长方体。**精确位置** 可输入中心坐标，方向键微调 1 cm。原家具可分别改长、宽、高，也可旋转、复制、删除和撤销。沙盘会提示占位与墙、门洞、其他家具相交或超出户型。
- **对比。** 在 **预设名称与文件** 填写名称，再点 **保存预设**。换个名字可另存一套，选中预设可以恢复整套布置。预设保存在当前浏览器和站点下，换设备或内外网地址时可用 JSON 文件导入导出。

## 家庭运行监测

宽屏打开沙盘，左侧显示网络波形、终端占比、NAS 容量、米家在线状态及运行日志。日志按北京时间滚入外网通断、网络采样、容量告警和设备动作回执。向上翻阅或点 **暂停滚动** 可以停在当前行，点 **继续滚动** 追到最新记录。用卡片内的筛选器只看告警或设备动作。手机点天气下方的 **运行监测** 展开。[运行监测实拍](00-docs/01-验收/家庭运行监测.png)

| 读数 | 来自哪里 |
| --- | --- |
| 外网流量与终端组成 | 公网标注 **演示数据**。本机实户读取路由器上报给 HA 的速率或累计收发字节。相邻字节读数按经过时间换算为 Mbit/s。计数器重置、过期或中断时波形留空。 |
| NAS 与米家 | 存储容量按主机和卷分别展示。连续两次独立采样达到 85% 触发提醒，连续两次低于 80% 恢复。米家在线数取同一次家庭快照。 |
| 面板往返 | 当前浏览器实测每次取得家庭快照所用的毫秒数，涵盖网络传输和服务端处理。 |

实户趋势在面板读取期间积累。服务在内存中保留最近 96 条家庭事件，重启后重新记录。[配置路由器与 NAS](#接入路由器与-nas)

## 滨海新区天气与节日

点沙盘左上方的 **滨海新区** 打开天气卡。默认跟随天津市滨海新区的区级天气：晴天展台干燥，下雨时出现雨线和湿面倒影，下雪时飘雪并覆盖室外展台。点 **晴景、下雨、下雪** 可以预览，点 **实况** 恢复自动同步。卡片中的气温和逐小时降水始终来自天气服务。[天气与节日实拍](00-docs/01-验收/滨海新区-天气与节日.png)

天气采用 Open-Meteo 的当前模型数据，本机缓存 15 分钟。卡片提供有效时间、取数时间、当日高低温、风速和未来 6 小时的降水量。上游中断时保留上次读数并标记待更新，自动模式暂停雨雪。预报使用项目配置中的区级代表点。[天气配置](config/weather-location.json) · [Open-Meteo 数据说明](https://open-meteo.com/en/docs)

节日倒计时在北京时间零点更新。传统节日取自香港天文台的公历农历对照表。假期和调休补班按国务院公告整理的年度日历每日同步，卡片可打开公告原文。离线时沿用上次成功记录，也可读取随附的 2026、2027 年放假安排。[天文台对照表](https://www.hko.gov.hk/tc/gts/time/conversion.htm) · [年度日历](https://github.com/NateScarlet/holiday-cn) · [日历数据许可](config/holidays/LICENSE)

## 小鹏新 P7 车家联动与小鹏信息桥接

在沙盘入户侧扩展配套车位展台并停放 **1:1 星瀚绿小鹏新 P7（E29）** 轻量化模型（已同步 v0.5.5 车身与白色十字轮毂，[车体模型](web/assets/xpeng-p7-e29.glb) · [导出脚本](tools/export_p7_asset.py)），联动白模 / 精装切换、夜景前后灯带与充电呼吸、雨夜展台倒影及降雪效果；点击车身或悬浮车况标签可查看车况详情与特写。

- **固定车况中转槽位（[vehicle.py](vehicle.py)）**：提供 `/api/vehicle`（别名 `/api/vehicle/telemetry`）持久化接口，支持结构化 JSON 与中文通知文本双格式解析，保留最近历史与差值并记入左侧 `CAR` 运行日志；独立加盐哈希 `X-Vehicle-Token` 严格限于 `/api/vehicle*` 读写，不可访问米家控制与入户设定，并内置时间戳防倒退与连续重复去重保护（`v0.4.2`）。
- **零依赖安卓 App「小鹏信息桥接」（[android-bridge/](android-bridge/)，`v0.1.1`）**：基于官方 Android 35 SDK 原生 `AppWidgetHost` + `NotificationListenerService` 实现，**无需无障碍权限**、无第三方依赖。仅监听小鹏 App（`com.xiaopeng.mycarinfo`）且主动跳过车牌号节点，读取桌面小组件明文电量（`charge_soc`）、续航（`odometer_info`）、更新时间戳（`calender`）及蓝牙锁车/充电通知后直推 `/api/vehicle`。默认零高频轮询，App 内支持自设 **主动刷新频率**（默认关闭，可选 30 分钟–4 小时）与 **自动上报间隔**（默认 30 分钟，可选有变化即报–2 小时）。本地一键编译签名：`powershell -ExecutionPolicy Bypass -File .\android-bridge\build_apk.ps1`。

## 实户接入

实户通过本机服务连接 **Home Assistant（HA）**。米家通过设备映射接入，路由器和 NAS 通过只读监测映射接入。

### 接入米家

在 HA 配置小米官方 Xiaomi Home Integration，完成米家账号授权，再到「开发者工具 → 状态」找到设备的实体 ID。[小米官方集成](https://github.com/XiaoMi/ha_xiaomi_home) · [Home Assistant REST API](https://developers.home-assistant.io/docs/api/rest/)

1. 在项目的 `local/` 目录创建 `entities.json`。键是沙盘设备槽位，值是自己在 Home Assistant 查到的 `entity_id`。可以先接一盏客厅灯，再按需增加其他设备。[完整映射示例](config/entities.example.json)

   ```json
   {
     "living_light": "light.your_living_room_light"
   }
   ```

2. 在 Home Assistant 个人资料页创建长期访问令牌。设置 `JULONG_HA_URL` 和 `JULONG_HA_TOKEN`，用 `--live` 启动。以下 PowerShell 示例会隐藏输入的令牌字符。自定义映射路径可通过 `JULONG_HA_MAP` 指定。

   ```powershell
   $env:JULONG_HA_URL = 'http://homeassistant.local:8123'
   $haSecret = Read-Host 'Home Assistant 令牌' -AsSecureString
   $env:JULONG_HA_TOKEN = [System.Net.NetworkCredential]::new('', $haSecret).Password
   py -3 server.py --live --port 8766 --open
   ```

3. 顶部工具栏显示 **小米家庭** 后，操作已绑定的单台设备并核对实物。服务每 8 秒同步一次，发送动作后会回读设备状态。场景中如有动作失败或仍待反馈，后续动作会停止，已完成项保留回执。

### 接入路由器与 NAS

在 HA 取得路由器或 NAS 的传感器实体后，将映射示例复制到 `local/monitor.json`，替换为真实实体 ID，并删除缺少的指标。本机使用上方的 HA 地址、令牌和 `--live` 启动方式。仅查看路由器或 NAS 时，可单独配置监测映射。可用 `JULONG_MONITOR_MAP` 指定其他位置。[只读监测映射示例](config/monitor.example.json)

### 接入小鹏 P7 车况中转槽位

4070 实户服务通过 [vehicle.py](vehicle.py) 在 `local/vehicle.sqlite3` 持久化真实读数并标示采样时间与过期状态（超过 24 小时标记过期），具体协议与安卓源码见上方「[小鹏新 P7 车家联动与小鹏信息桥接](#小鹏新-p7-车家联动与小鹏信息桥接)」：

1. **快速实车对表**：打开顶部工具栏或悬浮车标进入小鹏 P7 车况面板，在「快速实车对表」填入原车仪表电量 `%` 与续航 `km` 即可校准基线。
2. **手机端接入（小鹏信息桥接 / 独立令牌）**：在车况面板「配置接入」生成独立推送令牌（磁盘仅在 `local/vehicle-token.json` 保存加盐哈希；命令行可执行 `py -3 vehicle.py --init-token local/vehicle-token.json`）。安装 `android-bridge/` 编译产出的「小鹏信息桥接」APK 后，依次点「绑定 4×2」→「去开启通知使用权」→ 粘贴令牌保存并点「立即同步」即可（支持公网 HTTPS / 局域网 / Tailscale 一键切换）。
3. **第三方推送 / 共享副账号**：外部脚本或车内副机亦可在请求头携带 `Authorization: Bearer <令牌>` 或 `X-Vehicle-Token: <令牌>` 向 `/api/vehicle` 提交 JSON 或 `{"text": "...", "source": "phone_notify"}`。

## 智能体接手指南

为便于其他 AI 智能体快速理解项目上下文并安全接手开发，建议按以下顺序与约定开展工作：

### 1. 必读上下文顺序

1. [AGENTS.md](AGENTS.md)：项目长期约束、坐标系换向、烘焙与版本更新硬性规范。
2. 本文档（[README.md](README.md)）：当前阶段、已完成/未完成边界、运行模式与验证命令。
3. [产品总览 PRD](00-docs/00-PRD/01-产品总览PRD.md)、[当前版本计划与验收](00-docs/00-PRD/02-当前版本计划.md)、[全屋设备与家庭状态沙盘 PRD](00-docs/00-PRD/03-全屋设备与家庭状态沙盘PRD.md)、[大屏交互样稿](00-docs/00-PRD/04-赛博数字大屏样稿.html)：业务口径、已验收里程碑与二/三期规划。
4. [CHANGELOG.md](CHANGELOG.md)（最近 5 个版本）与 [CHANGELOG-历史归档.md](CHANGELOG-历史归档.md)。

### 2. 代码结构速览

| 模块 / 目录 | 职责说明 |
| --- | --- |
| [server.py](server.py) | HTTP 服务入口、CLI 参数解析、Origin/Auth 校验、静态资源与 `/api/*` 路由（含 `VERSION` 常量） |
| [home.py](home.py) | 演示家庭（SQLite）、Home Assistant REST 适配器（`--live`）、9 空间 / 16 槽位与 4 场景预检/回执 |
| [mijia.py](mijia.py)、[tools/mijia_setup.py](tools/mijia_setup.py) | 米家云端直连适配器（`--mijia`）、MIoT 规格缓存、3D 标签锚点持久化与小米路由器监测 |
| [synology.py](synology.py)、[monitor.py](monitor.py)、[outdoor.py](outdoor.py) | 群晖 DSM 只读存储采集、家庭网络/存储波形与事件流、滨海新区天气与农历/节日日历 |
| [vehicle.py](vehicle.py)、[android-bridge/](android-bridge/) | 小鹏 P7 车况槽位与通知文本解析、`X-Vehicle-Token` 鉴权、自研零依赖 Android 桥接源码与 APK 构建脚本 |
| [auth.py](auth.py)、[web/login.html](web/login.html) | 主入户密码 + 限时临时密码（`--add-temp`）、HMAC 会话 Cookie 与防爆破锁定 |
| [web/plan.js](web/plan.js)、[web/model.js](web/model.js)、[web/ink.js](web/ink.js)、[web/room-lights.js](web/room-lights.js)、[web/viewer.js](web/viewer.js)、[web/app.js](web/app.js) | 镜像平面与设备锚点定义、白模/精装几何、三渲二描边、分房间受光、镜头/取景、前端主控与状态同步 |
| [web/renovation.js](web/renovation.js)、[web/monitor.js](web/monitor.js)、[web/vehicle-3d.js](web/vehicle-3d.js) | 装修量尺与试摆、运行监测图表与日志、小鹏 E29 三维车模与车况面板 |
| [tools/](tools/)、[ops/](ops/) | 地面烘焙（`bake_surfaces.py`）、P7 模型导出（`export_p7_asset.py`）、Windows 统一计划任务与公网 Caddy 部署模板 |

### 3. 接手关键约束

- **镜像坐标系**：[聚龙湾-A1-边户.png](聚龙湾-A1-边户.png) 为原始图面；实际户型为原图**左右镜像**（俯视入户和阳台在右、主卧在左），平面坐标、墙洞与设备点位统一维护在 [web/plan.js](web/plan.js)。
- **地面烘焙联动**：修改墙体、固定家具或地面铺装后，必须运行 `python tools/bake_surfaces.py --channel msedge` 重新生成白模（`1024×1024`）和精装（`1536×1536`）地面贴图。
- **运行环境区分**：演示模式仅用 Python 3.10+ 标准库即可运行；`--mijia` 模式依赖 `mijiaAPI`，须使用项目虚拟环境 `.venv\Scripts\python.exe` 启动。
- **敏感数据边界**：所有密码哈希、米家登录态、NAS 凭据、设备映射和运行库文件统一放在 `local/`（已在 `.gitignore` 中忽略）；参考模板在 [config/](config/)，**严禁将 `local/` 下的密钥、令牌或设备 ID 写入源码或提交到 Git**。
- **版本与变更记录**：每次交付前同步更新 [server.py](server.py) 的 `VERSION` 与 [CHANGELOG.md](CHANGELOG.md)（`CHANGELOG.md` 最多保留最近 5 个版本，较早条目移入 [CHANGELOG-历史归档.md](CHANGELOG-历史归档.md)）。

### 4. 回归与验证命令

从项目根目录运行单元测试（当前共 **53 项**，使用临时数据库与模拟服务）：

```bash
python -m unittest discover -s tests -v
```

如果本地使用项目虚拟环境，可执行 `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`。

<details>
<summary>浏览器回归与地面烘焙</summary>

在安装了 Python Playwright 和 Edge 的开发机上，可按模块运行端到端回归：

- `python tests/check_render_styles.py`：桌面与手机布局、双材质、日夜照明及设备操作
- `python tests/check_exploded.py`：爆炸分层、点选、右键平移和双指手势
- `python tests/check_turntable.py`：定角巡转和房间特写
- `python tests/check_outdoor.py`：天气与节日联动
- `python tests/check_vehicle.py`：E29 车体联动与车况面板
- `python tests/check_monitor.py`：动态图表、设备回执、日志滚动、断开与恢复、手机监测抽屉及实户缺测
- `python tests/check_renovation.py`：装修试摆在二维与三维视图间的状态同步与预设保存
- `node --test tests/mirrored-layout.mjs`：镜像几何坐标与设备点位回归（2 项）

墙高暂按 2.70 m、门高按 2.10 m 建模，家具及设备高度待现场核量。修改固定几何或铺装后，运行 `python tools/bake_surfaces.py --channel msedge`。烘焙器从 64 个方向计算地面遮蔽，生成 1024 × 1024 的白模贴图与 1536 × 1536 的精装贴图。

</details>

<details>
<summary>统一实户服务与内外网 / Tailscale / 公网入口部署</summary>

现在统一由 4070 主机端口 `18765` 上的单个 `--mijia` 实户实例同时承载本机、家庭内网、Tailscale 私网与公网入口，并通过 `--auth-file local/panel-auth.json` 强制校验入户密码与签名会话 Cookie。[本机](http://127.0.0.1:18765/) · [家庭内网](http://192.168.31.102:1286/) · [公网入口](https://118.196.107.182:1286/)

- **入户密码设置与修改**：在项目根目录运行 `py -3 auth.py --set local/panel-auth.json`，密码以加盐 PBKDF2-SHA256 哈希保存，不存明文；同一客户端连续输错 5 次或全局累计 20 次将锁定 5 分钟。如需签发限时访客/临时密码，可运行 `py -3 auth.py --add-temp local/panel-auth.json --hours 24`（不影响主密码与既有会话，到期后临时密码及对应会话自动失效；可用 `--clear-temp local/panel-auth.json` 立即清空）。
- **一键部署 / 恢复统一服务**：在管理员 PowerShell 运行 `powershell.exe -ExecutionPolicy RemoteSigned -File .\ops\Install-WindowsUnified.ps1`，将注册唯一常驻计划任务 `Julongwan-Home-Panel`，清理旧的多实例任务，并挂载 `tailscale serve --bg --tcp=18765 tcp://127.0.0.1:18765`。
- **家庭内网与公网网关**：家庭网卡将 TCP 1286 转发至 `127.0.0.1:18765`；公网由火山云 Caddy（`julong-public.service`）经 Tailscale 转发到同一个服务，各入口均校验 `Host` 与写请求 `Origin`（公网写 Cookie 附加 `Secure`）。
- **调试完成后适时关闭公网**：到火山云停用 `systemctl disable --now julong-public.service` 即可切断公网，本机、`192.168.31.102:1286` 与 Tailscale 私网入口不受影响。停用全部远程端口可执行 `tailscale serve --tcp=18765 off`，停止本机常驻服务可执行 `Stop-ScheduledTask -TaskName Julongwan-Home-Panel`。

仓库保留了统一安装脚本及公网网关模板。[统一部署脚本](ops/Install-WindowsUnified.ps1) · [网关配置参考](ops/public/)

</details>

本项目随附的 Three.js r180、OrbitControls 和 RoundedBoxGeometry 采用 MIT 许可证。[第三方许可证](web/vendor/three/LICENSE)
