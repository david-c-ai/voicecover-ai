# VoiceCover AI — 跨平台 AI 声纹克隆与歌声试唱 App

兼容 **Android & iOS** 的 AI 声音克隆与歌声替换试唱应用全栈工程（Phase 1 MVP + Phase 2 可插拔 GPU 算法接口）。

## 工程目录结构

```text
app/
├── mobile/                  # Flutter 跨端应用 (Android & iOS)
│   ├── lib/                 # 声音克隆舱、选歌与导入、双轨试听器、状态与 API 客户端
│   ├── android/             # Kotlin 原生音频录制/质检与双轨混音引擎桥接
│   └── ios/                 # Swift AVAudioEngine 录制/混音与混响桥接
├── miniprogram/             # 原生微信小程序 (微信开发者工具直导运行)
├── backend/                 # FastAPI 业务 API、SQLite/PostgreSQL 元数据与 WebSocket 任务流
├── ai_engine/               # 音频质检、音域分析、人声分离、Zero-shot/Fine-tuned SVC 与自动母带
├── web_preview/             # 浏览器即开即用移动端体验版 (Web Audio API 双轨混音 + 麦克风录音)
├── tests/                   # 自动化测试套件 (pytest)
└── infra/                   # Docker / GPU 容器编排与部署配置
```

## 快速启动（后端 + AI 音频引擎 + Web 体验版）

### 1. 启动后端服务（Windows PowerShell / Linux / macOS）

```powershell
# 确保已安装依赖 (fastapi, uvicorn, pydantic, numpy, scipy, sqlalchemy, websockets, python-multipart)
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

启动后访问：
- **移动端交互体验页（支持真实麦克风录音 + 双轨试听对比）**：`http://127.0.0.1:8000/`
- **OpenAPI / Swagger 文档**：`http://127.0.0.1:8000/docs`

### 2. 运行自动化测试

```powershell
pytest -v
```

### 3. 运行 Flutter Android & iOS 客户端

需先安装 [Flutter SDK 3.24+](https://docs.flutter.dev/get-started/install)：

```bash
cd mobile
flutter pub get
# 连接 Android 模拟器 / 真机或 iOS 模拟器后运行，指定后端地址：
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000
```

## 启用 GPU 生产级开源模型（RTX 5080 / 云端 A10 / L4）

默认模式下 `ai_engine` 使用内置的 **DSP 频谱包络声纹转换 + 音高自适应引擎**，无需下载数 GB 权重即可完整跑通端到端音频处理链路。

如需切换至生产级深度学习模型（BS-RoFormer + Seed-VC / RVC v2），在环境变量中配置：

```bash
SVC_ENGINE_MODE=seed_vc          # dsp | seed_vc | rvc
SEPARATOR_ENGINE_MODE=bs_roformer # dsp | bs_roformer | demucs
SEED_VC_REPO_DIR=/models/seed-vc
RVC_WEIGHTS_DIR=/models/rvc_weights
```

详见 `infra/Dockerfile.ai-gpu` 与 `ai_engine/README.md`。
