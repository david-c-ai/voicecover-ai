package com.voicecover.voicecover_ai

import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine

class MainActivity : FlutterActivity() {
    private var audioPlugin: VoiceCoverAudioPlugin? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        audioPlugin = VoiceCoverAudioPlugin(flutterEngine.dartExecutor.binaryMessenger)
    }
}
