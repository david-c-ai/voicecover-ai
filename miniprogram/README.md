# VoiceCover AI — 微信小程序端

原生微信小程序工程（WXML / WXSS / JS），零编译依赖，可直接导入 **微信开发者工具** 运行与真机预览。

## 功能概览

1. **声音克隆舱（`pages/clone`）**：
   - 获取动态活体防伪口令，使用 `wx.getRecorderManager()` 录制 44.1kHz 人声；
   - 支持极速模式（Zero-shot）与高保真精调（Fine-tuned），支持「建模后自动销毁原始录音」；
   - 管理个人声纹库、查看识别音域与信噪比、一键彻底物理删除；
   - 顶部状态栏可随时修改后端服务器地址（默认 `http://127.0.0.1:8000`）。
2. **曲库试唱（`pages/songs`）**：
   - 按选中声纹的音域自动排序歌曲匹配度并推荐升降调；
   - 支持 `wx.chooseMessageFile` 从微信聊天记录导入本地音频（MP3/WAV/M4A）并自动云端人声/伴奏分离；
   - 支持「试听 30s 副歌」与「合成全曲」。
3. **AI 双轨试听台（`pages/player`）**：
   - WebSocket + 轮询双通道跟踪合成进度；
   - 3 路 `wx.createInnerAudioContext()` 同步播放，实现 **0ms 原唱 ↔ AI 声线无缝切换**与独立人声/伴奏音量调节；
   - 支持 `±6 半音` 升降调、4 种空间混响预设重算及 AI 隐形数字水印核验。

## 本地运行与真机调试步骤

1. **启动后端服务**（在项目根目录 `f:\workspace\project\app` 执行）：
   ```powershell
   python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
   ```
2. **导入微信开发者工具**：
   - 打开「微信开发者工具」→「导入项目」→ 目录选择 `f:\workspace\project\app\miniprogram`；
   - AppID 可先选「测试号」体验，上线前替换为你自己的小程序 AppID；
   - 详情 → 本地设置 → 勾选 **「不校验合法域名、web-view、TLS 版本以及 HTTPS 证书」**（`project.config.json` 已默认关闭校验）。
3. **手机真机预览**：
   - 确保手机与电脑处于同一 Wi-Fi；
   - 在小程序首页顶部点击「修改」，将服务器地址改为 `http://<电脑局域网IP>:8000`（如 `http://192.168.1.100:8000`）即可真机录音并试听。
4. **正式发布上架注意事项**：
   - 微信正式版小程序要求后端必须使用已备案的 **HTTPS / WSS** 域名，并在微信公众平台「开发管理 → 服务器域名」中配置 `request`、`uploadFile`、`downloadFile` 和 `socket` 合法域名；
   - 涉及 AI 声音合成类目，需在小程序后台补充对应隐私保护指引与深度合成合规标识。
