import 'package:flutter/services.dart';

/// Platform channel bridge to native Android (Kotlin AudioRecord/MediaPlayer)
/// and iOS (Swift AVAudioEngine) low-latency recording & dual-track AB mixing.
class NativeAudioBridge {
  static const MethodChannel _method =
      MethodChannel('com.voicecover.ai/audio');
  static const EventChannel _meter =
      EventChannel('com.voicecover.ai/audio_meter');

  /// Emits real-time recording telemetry: { "rmsDb": double, "clipping": bool }
  static Stream<Map<String, dynamic>> get levelStream => _meter
      .receiveBroadcastStream()
      .map((event) => Map<String, dynamic>.from(event as Map));

  static Future<String> startRecording({
    required String outputPath,
    int sampleRate = 48000,
  }) async {
    final path = await _method.invokeMethod<String>('startRecording', {
      'outputPath': outputPath,
      'sampleRate': sampleRate,
    });
    return path ?? outputPath;
  }

  static Future<String> stopRecording() async {
    final path = await _method.invokeMethod<String>('stopRecording');
    return path ?? '';
  }

  /// Load synchronized AI vocal, original vocal & instrumental tracks into native mixer.
  static Future<void> loadDualTracks({
    required String aiVocalUrl,
    required String origVocalUrl,
    required String instrumentalUrl,
  }) async {
    await _method.invokeMethod('loadDualTracks', {
      'aiVocalUrl': aiVocalUrl,
      'origVocalUrl': origVocalUrl,
      'instrumentalUrl': instrumentalUrl,
    });
  }

  static Future<void> playDualTracks() => _method.invokeMethod('playDualTracks');

  static Future<void> pauseDualTracks() =>
      _method.invokeMethod('pauseDualTracks');

  static Future<void> stopDualTracks() => _method.invokeMethod('stopDualTracks');

  /// Instant 0ms AB switch between AI vocal (`useAiVocal = true`) and Original (`false`).
  static Future<void> setActiveVocal({required bool useAiVocal}) =>
      _method.invokeMethod('setActiveVocal', {'useAiVocal': useAiVocal});

  static Future<void> setMixVolumes({
    required double vocalGain,
    required double instrumentalGain,
  }) =>
      _method.invokeMethod('setMixVolumes', {
        'vocalGain': vocalGain,
        'instrumentalGain': instrumentalGain,
      });

  static Future<void> setReverbPreset(String preset) =>
      _method.invokeMethod('setReverbPreset', {'preset': preset});
}
