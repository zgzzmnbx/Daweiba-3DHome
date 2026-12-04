# Daweiba 3DHome · 聚龙湾家庭沙盘

聚龙湾 A1 镜像户型的交互式 3D 沙盘。可以在不同房间查看智能家居、预览生活场景、试摆家具，并在同一页面查看家庭网络与存储。

[**公网演示**](https://118.196.107.182:1286/?style=studio&time=night) · [快速开始](#快速开始) · [下一步待办](#下一步待办) · [配置实户](#实户接入) · [v0.4.3](CHANGELOG.md) · [更新记录](CHANGELOG.md)

![Daweiba 3DHome 夜景实拍。顶部是沙盘工具栏，中央是可旋转的镜像户型，左侧显示网络、家庭存储和运行日志，右侧是房间控制。](00-docs/01-验收/家庭运行监测.png)

> [!NOTE]
> 离线克隆后直接运行 `server.py --open` 可体验免登录演示家庭（含 **9 个空间、16 个模拟设备槽位和 4 个生活场景**）。4070 实户主机的本机、家庭内网、Tailscale 与公网入口已统一切换为 `--mijia --auth-file` 实户服务，启用入户密码鉴权与独立车况推送令牌。

[装修试摆](https://118.196.107.182:1286/?mode=renovation&style=studio) · [爆炸视图](https://118.196.107.182:1286/?view=exploded&style=studio&time=night) · [白模日景](https://118.196.107.182:1286/?style=clay&time=day) · [精装雨夜](https://118.196.107.182:1286/?style=studio&time=night&weather=rain) · [冬夜飘雪](https://118.196.107.182:1286/?style=studio&time=night&weather=snow) · [赛博监测](https://118.196.107.182:1286/?theme=cyber&monitor=open&style=studio&time=night)

## 下一步待办

- [x] **米家实户直连与统一鉴权**。已完成米家账号设备目录同步、全属性控制面板、3D 赛博设备标签锚点与入户密码鉴权，按需补齐现场点位核量。
- [x] **小米路由器与群晖 NAS 实时监测**。已接入小米路由器 WAN 状态、上下行速率与在线终端数，以及群晖 DS220j 各存储卷与外接 USB 容量监测（威联通按需补接）。
- [x] **小鹏新 P7 3D 联动、车况中转槽位与安卓桥接**。已完成入户侧 1:1 星瀚绿 E29 联动、`vehicle.py` 作用域令牌中转与自研零依赖安卓 App「小鹏信息桥接」（`v0.1.1`）实车打通；后续可按需迁至共享副账号旧机常驻。

[查看实户接入与验收标准](00-docs/00-PRD/02-当前版本计划.md#下一步待办)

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

## 开发与文档

| 想了解 | 从这里开始 |
| --- | --- |
| 户型如何标定、镜像及布置设备点位 | [原始户型图](聚龙湾-A1-边户.png) · [米制平面数据](web/plan.js) · [产品 PRD](00-docs/00-PRD/01-产品总览PRD.md) |
| 三渲二如何呈现材质、轮廓和房间受光 | [住宅模型](web/model.js) · [描线渲染](web/ink.js) · [房间照明](web/room-lights.js) |
| 设备、场景与车况中转如何接入 | [家庭状态与场景](home.py) · [本机 HTTP 服务](server.py) · [车况中转模块](vehicle.py) |
| 小鹏手机端桥接与模型导出工具 | [小鹏信息桥接安卓工程](android-bridge/) · [P7 模型导出脚本](tools/export_p7_asset.py) |
| 已交付功能与下一步规划 | [版本验收记录](00-docs/00-PRD/02-当前版本计划.md) · [家庭网络、双 NAS 与天气规划](00-docs/00-PRD/03-全屋设备与家庭状态沙盘PRD.md) · [大屏交互样稿](00-docs/00-PRD/04-赛博数字大屏样稿.html) |

从项目根目录运行协议回归（共 51 项单元测试）。测试使用临时数据库和模拟 Home Assistant 服务。

```bash
python -m unittest discover -s tests -v
```

<details>
<summary>浏览器回归与地面烘焙</summary>

在安装了 Python Playwright 和 Edge 的开发机上，运行 `python tests/check_render_styles.py` 验证桌面与手机布局、双材质、日夜照明及设备操作。`python tests/check_exploded.py` 验证分层、点选、右键平移和双指手势，`python tests/check_turntable.py` 验证定角巡转和房间特写，`python tests/check_outdoor.py` 验证天气与节日，`python tests/check_vehicle.py` 验证 E29 车体联动与车况面板，`python tests/check_monitor.py` 验证动态图表、设备回执、日志滚动、断开与恢复、手机监测抽屉及实户缺测。镜像几何可用 Node.js 运行 `node --test tests/mirrored-layout.mjs`。

墙高暂按 2.70 m、门高按 2.10 m 建模，家具及设备高度待现场核量。修改固定几何或铺装后，运行 `python tools/bake_surfaces.py --channel msedge`。烘焙器从 64 个方向计算地面遮蔽，生成 1024 × 1024 的白模贴图与 1536 × 1536 的精装贴图。

</details>

<details>
<summary>统一实户服务与内外网 / Tailscale / 公网入口部署</summary>

现在统一由 4070 主机端口 `18765` 上的单个 `--mijia` 实户实例同时承载本机、家庭内网、Tailscale 私网与公网入口，并通过 `--auth-file local/panel-auth.json` 强制校验入户密码与签名会话 Cookie。[本机](http://127.0.0.1:18765/) · [家庭内网](http://192.168.31.102:1286/) · [公网入口](https://118.196.107.182:1286/)

- **入户密码设置与修改**：在项目根目录运行 `py -3 auth.py --set local/panel-auth.json`，密码以加盐 PBKDF2-SHA256 哈希保存，不存明文；同一客户端连续输错 5 次或全局累计 20 次将锁定 5 分钟。
- **一键部署 / 恢复统一服务**：在管理员 PowerShell 运行 `powershell.exe -ExecutionPolicy RemoteSigned -File .\ops\Install-WindowsUnified.ps1`，将注册唯一常驻计划任务 `Julongwan-Home-Panel`，清理旧的多实例任务，并挂载 `tailscale serve --bg --tcp=18765 tcp://127.0.0.1:18765`。
- **家庭内网与公网网关**：家庭网卡将 TCP 1286 转发至 `127.0.0.1:18765`；公网由火山云 Caddy（`julong-public.service`）经 Tailscale 转发到同一个服务，各入口均校验 `Host` 与写请求 `Origin`（公网写 Cookie 附加 `Secure`）。
- **调试完成后适时关闭公网**：到火山云停用 `systemctl disable --now julong-public.service` 即可切断公网，本机、`192.168.31.102:1286` 与 Tailscale 私网入口不受影响。停用全部远程端口可执行 `tailscale serve --tcp=18765 off`，停止本机常驻服务可执行 `Stop-ScheduledTask -TaskName Julongwan-Home-Panel`。

仓库保留了统一安装脚本及公网网关模板。[统一部署脚本](ops/Install-WindowsUnified.ps1) · [网关配置参考](ops/public/)

</details>

本项目随附的 Three.js r180、OrbitControls 和 RoundedBoxGeometry 采用 MIT 许可证。[第三方许可证](web/vendor/three/LICENSE)
