# 通用 3D 沙盘风格提示词

把 `{主题}` 换成「城市更新」「工业园区」或「博物馆导览」，将整段发给能制作网页的智能体。

## 可复制提示词

```text
围绕「{主题}」制作可旋转、缩放、点选的全屏 3D 沙盘网页。按主题设计区域和代表性对象，保持比例和空间关系清楚。需要展示内部时采用剖切或分层。

用正交斜俯视呈现微缩模型。三渲二采用低饱和哑光材质、分阶明暗和柔和的接触阴影，根据几何深度和法线变化轻描边。

让沙盘占据主画面。顶部集中一条线性图标工具栏，左侧放概况，右侧按点选展示详情。浮层共用炭灰底色、细边框和小圆角，开合时按剩余空间调整取景。模型高亮与面板选中同步，可用颜色、灯光或动线表现主题相关状态。需要示例数据时标注「演示」。
```

## 可选源码参考

上面的提示词可以单独使用。需要参考实现时，可直接读取聚龙湾已公开的源码。[相机取景](https://raw.githubusercontent.com/zgzzmnbx/Daweiba-3DHome/cccbb757a74c218cb805f89c8ca6e4d6d64fb472/web/viewer.js) · [模型材质](https://raw.githubusercontent.com/zgzzmnbx/Daweiba-3DHome/cccbb757a74c218cb805f89c8ca6e4d6d64fb472/web/model.js) · [轮廓渲染](https://raw.githubusercontent.com/zgzzmnbx/Daweiba-3DHome/cccbb757a74c218cb805f89c8ca6e4d6d64fb472/web/ink.js) · [状态同步](https://raw.githubusercontent.com/zgzzmnbx/Daweiba-3DHome/cccbb757a74c218cb805f89c8ca6e4d6d64fb472/web/app.js)
