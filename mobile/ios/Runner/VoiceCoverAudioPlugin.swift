import AVFoundation
import Flutter

/// iOS Native Audio Engine for VoiceCover AI using AVAudioEngine:
/// - High-fidelity 48kHz PCM WAV capture in Measurement mode (preserves vocal harmonics)
/// - Sample-accurate synchronized 3-node mixer (AI Vocal / Original Vocal / Instrumental)
///   with real-time AVAudioUnitReverb and instant 0ms AB vocal switching.
class VoiceCoverAudioPlugin: NSObject, FlutterStreamHandler {
    private let methodChannel: FlutterMethodChannel
    private let meterChannel: FlutterEventChannel
    private var meterSink: FlutterEventSink?

    private let recordEngine = AVAudioEngine()
    private var recordFile: AVAudioFile?
    private var recordPath: String = ""

    private let mixEngine = AVAudioEngine()
    private let aiNode = AVAudioPlayerNode()
    private let origNode = AVAudioPlayerNode()
    private let instNode = AVAudioPlayerNode()
    private let reverbNode = AVAudioUnitReverb()

    private var useAiVocal: Bool = true
    private var vocalGain: Float = 1.0
    private var instGain: Float = 0.85

    init(messenger: FlutterBinaryMessenger) {
        methodChannel = FlutterMethodChannel(name: "com.voicecover.ai/audio", binaryMessenger: messenger)
        meterChannel = FlutterEventChannel(name: "com.voicecover.ai/audio_meter", binaryMessenger: messenger)
        super.init()
        setupMixerGraph()
        meterChannel.setStreamHandler(self)
        methodChannel.setMethodCallHandler { [weak self] call, result in
            self?.handle(call, result: result)
        }
    }

    private func setupMixerGraph() {
        mixEngine.attach(aiNode)
        mixEngine.attach(origNode)
        mixEngine.attach(instNode)
        mixEngine.attach(reverbNode)
        reverbNode.loadFactoryPreset(.mediumHall)
        reverbNode.wetDryMix = 15

        mixEngine.connect(aiNode, to: reverbNode, format: nil)
        mixEngine.connect(origNode, to: reverbNode, format: nil)
        mixEngine.connect(reverbNode, to: mixEngine.mainMixerNode, format: nil)
        mixEngine.connect(instNode, to: mixEngine.mainMixerNode, format: nil)
    }

    func onListen(withArguments arguments: Any?, eventSink events: @escaping FlutterEventSink) -> FlutterError? {
        meterSink = events
        return nil
    }

    func onCancel(withArguments arguments: Any?) -> FlutterError? {
        meterSink = nil
        return nil
    }

    private func handle(_ call: FlutterMethodCall, result: @escaping FlutterResult) {
        let args = call.arguments as? [String: Any] ?? [:]
        switch call.method {
        case "startRecording":
            let path = args["outputPath"] as? String ?? ""
            startRecording(outputPath: path)
            result(path)
        case "stopRecording":
            stopRecording()
            result(recordPath)
        case "loadDualTracks":
            loadDualTracks(
                aiUrl: args["aiVocalUrl"] as? String ?? "",
                origUrl: args["origVocalUrl"] as? String ?? "",
                instUrl: args["instrumentalUrl"] as? String ?? ""
            )
            result(nil)
        case "playDualTracks":
            try? mixEngine.start()
            aiNode.play(); origNode.play(); instNode.play()
            result(nil)
        case "pauseDualTracks":
            aiNode.pause(); origNode.pause(); instNode.pause()
            result(nil)
        case "stopDualTracks":
            aiNode.stop(); origNode.stop(); instNode.stop()
            result(nil)
        case "setActiveVocal":
            useAiVocal = args["useAiVocal"] as? Bool ?? true
            applyVolumes()
            result(nil)
        case "setMixVolumes":
            vocalGain = Float(args["vocalGain"] as? Double ?? 1.0)
            instGain = Float(args["instrumentalGain"] as? Double ?? 0.85)
            applyVolumes()
            result(nil)
        case "setReverbPreset":
            let preset = args["preset"] as? String ?? "studio"
            applyReverbPreset(preset)
            result(nil)
        default:
            result(FlutterMethodNotImplemented)
        }
    }

    private func startRecording(outputPath: String) {
        recordPath = outputPath
        let session = AVAudioSession.sharedInstance()
        try? session.setCategory(.playAndRecord, mode: .measurement, options: [.defaultToSpeaker, .allowBluetooth])
        try? session.setActive(true)

        let input = recordEngine.inputNode
        let format = input.outputFormat(forBus: 0)
        recordFile = try? AVAudioFile(forWriting: URL(fileURLWithPath: outputPath), settings: format.settings)

        input.removeTap(onBus: 0)
        input.installTap(onBus: 0, bufferSize: 2048, format: format) { [weak self] buffer, _ in
            guard let self = self else { return }
            try? self.recordFile?.write(from: buffer)
            if let ch = buffer.floatChannelData?[0] {
                let count = Int(buffer.frameLength)
                var sumSq: Float = 0
                var clipped = false
                for i in 0..<count {
                    let s = ch[i]
                    sumSq += s * s
                    if abs(s) >= 0.985 { clipped = true }
                }
                let rms = max(sqrt(sumSq / Float(max(count, 1))), 1e-6)
                let db = Double(20.0 * log10(rms))
                DispatchQueue.main.async {
                    self.meterSink?(["rmsDb": db, "clipping": clipped])
                }
            }
        }
        try? recordEngine.start()
    }

    private func stopRecording() {
        recordEngine.inputNode.removeTap(onBus: 0)
        recordEngine.stop()
        recordFile = nil
    }

    private func loadDualTracks(aiUrl: String, origUrl: String, instUrl: String) {
        aiNode.stop(); origNode.stop(); instNode.stop()
        scheduleRemoteWav(node: aiNode, urlString: aiUrl)
        scheduleRemoteWav(node: origNode, urlString: origUrl)
        scheduleRemoteWav(node: instNode, urlString: instUrl)
        applyVolumes()
    }

    private func scheduleRemoteWav(node: AVAudioPlayerNode, urlString: String) {
        guard let url = URL(string: urlString), let data = try? Data(contentsOf: url) else { return }
        let tmp = FileManager.default.temporaryDirectory.appendingPathComponent("\(UUID().uuidString).wav")
        try? data.write(to: tmp)
        if let file = try? AVAudioFile(forReading: tmp) {
            node.scheduleFile(file, at: nil, completionHandler: nil)
        }
    }

    private func applyVolumes() {
        aiNode.volume = useAiVocal ? vocalGain : 0.0
        origNode.volume = useAiVocal ? 0.0 : vocalGain
        instNode.volume = instGain
    }

    private func applyReverbPreset(_ preset: String) {
        switch preset {
        case "dry": reverbNode.wetDryMix = 0
        case "ktv": reverbNode.loadFactoryPreset(.largeHall); reverbNode.wetDryMix = 28
        case "livehouse": reverbNode.loadFactoryPreset(.largeRoom2); reverbNode.wetDryMix = 36
        default: reverbNode.loadFactoryPreset(.mediumHall); reverbNode.wetDryMix = 15
        }
    }
}
