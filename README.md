# 聚龙湾 · 智能家居控制台

v0.1.0 · 聚龙湾 A1 镜像边户的全屏建筑微缩沙盘。白模和精装均可切换日景与雨夜。点选房间可打开小米设备控制卡片。按实户俯视，入户在右上，客厅和阳台在右，主卧在左。

## 内网与公网演示

连接家里 Wi-Fi 或有线局域网时，可直接打开[家庭内网沙盘](http://192.168.31.102:1286/)。内网和公网共用同一套演示设备。4070 的家庭网卡使用固定地址，Windows 将该地址的 TCP 1286 转到 `127.0.0.1:18765`。入站规则 `Julongwan-Demo-LAN-1286` 限定家庭网卡和 `192.168.31.0/24` 来源。

独立演示服务启动时读取 `local/lan-demo-origin.txt`，其中一行是内网根地址 `http://192.168.31.102:1286`。两个入口分别校验自己的 Host 和写请求的 Origin。

手机或电脑浏览器直接打开。普通入口记住本浏览器的选择，分享链接可指定材质和光照。[聚龙湾控制台](https://118.196.107.182:1286/) · [精装雨夜](https://118.196.107.182:1286/?style=studio&time=night) · [白模雨夜](https://118.196.107.182:1286/?style=clay&time=night) · [白模日景](https://118.196.107.182:1286/?style=clay&time=day)

公网访客共享一套模拟设备，状态保存在 4070 的 `local/public-demo.sqlite3`。本机演示另用 `local/demo.sqlite3`。真实米家由本机 `--live` 实例单独接入。

火山云 Caddy 监听 `1286/TCP`，经 Tailscale 连接 4070 的 `18765/TCP`，再转发到同端口的本机演示服务。使用时 4070 需要开机、联网。Windows 计划任务 `Julongwan-Public-Demo` 和云端 `julong-public.service` 均已设置开机启动。现有 IP 证书续期后由独立钩子重新加载。

遇到 Tailscale 中继线路时，云端最多等待 20 秒建立回源连接。浏览器并行预加载三维引擎，4070 按浏览器支持情况压缩脚本，参考原图在首次切换时载入。

- 暂停公网访问，在火山云执行 `systemctl disable --now julong-public.service`。恢复时执行 `systemctl enable --now julong-public.service`。
- 恢复 4070 演示服务，在管理员 PowerShell 的项目根目录运行 `powershell.exe -ExecutionPolicy RemoteSigned -File .\ops\public\Install-WindowsDemo.ps1`。仅停用本项目私网转发时执行 `tailscale serve --tcp=18765 off`。
- 云端网关、服务单元、续期钩子和 Windows 安装脚本保存在 [公网部署配置](ops/public/)。

## 打开控制台

Windows 双击根目录的 **启动聚龙湾控制台.bat**。启动器调用 Python 3，打开本机浏览器。默认地址为 `http://127.0.0.1:8765`，在启动窗口按 Ctrl+C 停止。以下命令也可从项目根目录启动控制台。

```powershell
py -3 server.py --open
```

macOS 或 Linux 使用 `python3 server.py --open`。需要 Python 3.10 及以上和可运行现代 JavaScript 的浏览器。Three.js 随项目提供，演示家庭可离线使用，无需安装 npm 或 Python 第三方包。端口已占用时可加 `--port 8766`。网页通过本机服务打开。

## 从沙盘控制房间

1. 普通入口首次打开为白模日景。点右上角“夜景”可在同一机位查看窗光、室外细雨和展台倒影，再点一次回到日景。拖动旋转，用滚轮或双指缩放，两种照明都可搭配“白模”或“精装”。“俯视”和“实户图”采用实户方向，“原图”可用来对照。
2. 点模型上的房间，或点左上角“聚龙湾”从九个房间中选择。桌面的设备卡片悬浮在右侧，手机从底部展开。点卡片上的“特写”可移近当前房间，点沙盘工具中的“复位视角”回到全户。夜景中开关灯或调亮度，会改变对应空间的受光。点图钉可定位设备控件。
3. 底部可切换“房间控制”“快捷场景”和“设备清单”。例如，点“快捷场景 → 观影”核对动作并执行，客厅主灯会调到 15%，窗帘合拢。清单支持筛选，点定位图标可直接调节对应设备。
4. 点卡片右上角的关闭按钮可收起卡片。沙盘工具最右端的“净览沙盘”可收起全部控制，只看户型。点“退出净览”或按 Esc 恢复。手机从右下角打开沙盘工具。

在立体视图中，停手 8 秒后镜头沿水平方向转动 45°，停留 3.5 秒再转下一档。移动鼠标、触屏或操作键盘即可接手。沙盘工具中的左右箭头可以手动转一档，中间的“自动巡转”可以暂停或恢复。选择房间特写后，镜头绕该房间转动。系统开启减少动态效果时，首次访问默认关闭自动巡转。

演示家庭包含 9 个空间、16 个设备槽位、4 组生活场景。玄关、餐厅和客厅保持开放。客厅窗帘对应相连的阳台外窗。设备位置与数量属于示例。演示状态保存在 `local/demo.sqlite3`。点右上角可查看家庭连接状态，左下角显示当前版本。

## 接入自己的小米家庭

先在 Home Assistant 安装小米官方 Xiaomi Home Integration，完成米家账号授权。确认需要接入的设备已出现在 HA，并在开发者工具的“状态”中查到其真实 entity_id。[小米官方安装与配置](https://github.com/XiaoMi/ha_xiaomi_home) · [HA REST API](https://developers.home-assistant.io/docs/api/rest/)

1. 新建 `local/entities.json`。可复制 [实体映射示例](config/entities.example.json)，保留已安装的设备槽位，把示例值换成 HA 中的真实 entity_id。下面是一盏客厅灯的最小配置。

   ```json
   {"living_light": "light.your_living_room_light"}
   ```

2. 在 Home Assistant 个人资料页创建长期访问令牌。在项目目录打开 PowerShell，设置 HA 地址，通过隐藏输入读入令牌并启动。下例使用独立端口，方便与演示家庭同时打开。

   ```powershell
   $env:JULONG_HA_URL = 'http://homeassistant.local:8123'
   $haSecret = Read-Host 'Home Assistant 令牌' -AsSecureString
   $env:JULONG_HA_TOKEN = [System.Net.NetworkCredential]::new('', $haSecret).Password
   py -3 server.py --live --port 8766 --open
   ```

   默认映射路径为 `local/entities.json`，也可通过 `JULONG_HA_MAP` 指定文件。令牌只由本机服务使用。浏览器通过同源接口读取已绑定实体的状态。窗口关闭后，以上临时环境变量随该 PowerShell 会话释放。

3. 确认连接模式显示“小米家庭”。先检查单设备的状态，调节一次并核对实物，再执行已核对的场景。未绑定、离线和只读设备按实际情况显示。灯光亮度、窗帘定位和空调设温控件按实体上报的能力开放。空调启动优先选择设备支持的制冷模式。

真实模式每 8 秒同步一次，切回页面或点击同步按钮也会刷新。写操作发送后回读，尚未达到目标值时显示待反馈。场景遇到失败或未确认的动作时停止后续项，保留已完成项。连接恢复后，从当前设备状态继续操作。

## 模型、规划与验证

| 内容 | 入口 |
| --- | --- |
| 需求、原图尺寸依据、Astra 白模参考、迭代路线 | [产品总览 PRD](00-docs/00-PRD/01-产品总览PRD.md) |
| 下一阶段规划 · 赛博数字大屏汇集网络、双 NAS、小米和天气 | [全屋设备与家庭状态沙盘 PRD](00-docs/00-PRD/03-全屋设备与家庭状态沙盘PRD.md) · [大屏交互样稿](00-docs/00-PRD/04-赛博数字大屏样稿.html) |
| 当前版本范围、验收结果与待现场联调项 | [当前版本计划](00-docs/00-PRD/02-当前版本计划.md) |
| 户型原件 | [聚龙湾 A1 边户图](聚龙湾-A1-边户.png) |
| 实户尺寸图 | [左右镜像矢量户型图](00-docs/01-验收/A1-实户镜像.svg) |
| 米制平面、墙洞、家具布局、设备点位 | [户型数据](web/plan.js) |
| 三渲二材质、家具、剖切墙帽和窗帘 | [三维住宅模型](web/model.js) |
| 轮廓与几何折线 | [描线渲染](web/ink.js) |
| 沉浸沙盘与悬浮卡片实拍 | [桌面白模](00-docs/01-验收/沉浸沙盘-桌面白模.png) · [手机精装](00-docs/01-验收/沉浸沙盘-手机精装.png) |
| 夜景展台与房间照明实拍 | [精装雨夜](00-docs/01-验收/微缩雨夜-精装.png) · [白模雨夜](00-docs/01-验收/微缩雨夜-白模.png) |
| 照明、窗帘、空调、插座、传感器与场景适配 | [设备与家庭状态](home.py) |

开间、纵向轮廓和门窗位置按平面图标定。层内墙高暂取 2.70 m，门高暂取 2.10 m。家具、窗台和设备高度待实测。俯视时图面上方朝上。

两套地面贴图保存在 `web/assets/`，随项目离线加载。调整户型、固定家具或铺装后，在开发机安装 Python Playwright，从项目根目录执行 `py tools/bake_surfaces.py --channel msedge` 重新烘焙。也可安装 Playwright Chromium 后省略 `--channel`。烘焙器从 64 个方向计算同一模型的地面遮蔽，生成 1024 × 1024 的白模素面和 1536 × 1536 的精装铺装。家具、地毯和玻璃用纯色材质着色，分阶受光、轮廓、设备灯光与窗帘继续实时绘制。

本地 Git 中，雨夜展台修订标记为 `v0.1.0-night-exhibit`，全屏悬浮卡片修订为 `v0.1.0-immersive`，双风格修订为 `v0.1.0-dual-style`，首次三渲二为 `v0.1.0`。原白模公网版本保存在 `backup/white-model-0.2.0`。

从项目根目录运行协议回归。

```powershell
py -m unittest discover -s tests -v
```

测试使用临时演示数据库和本机模拟 HA 服务。实物联动需要在绑定家庭完成现场验收。Three.js r180、OrbitControls 和 RoundedBoxGeometry 使用 MIT 许可证，授权文本随代码分发。[Three.js 许可证](web/vendor/three/LICENSE)

开发机安装 Edge 和 Python Playwright 后，运行 `py tests/check_render_styles.py` 可在独立演示库核对两种实际画面、旋转与净览、悬浮卡片的设备与场景操作、手机横竖屏以及二维回退。

运行 `py tests/check_turntable.py` 可通过房间标签的实际屏幕投影核对定角巡转、手动接管、特写中心和手机工具。
