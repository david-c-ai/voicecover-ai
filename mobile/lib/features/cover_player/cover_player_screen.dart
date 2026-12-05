import 'package:flutter/material.dart';

import '../../core/api_client.dart';
import '../../core/models.dart';
import '../../core/native_audio_bridge.dart';

class CoverPlayerScreen extends StatefulWidget {
  final VoiceCoverApiClient api;
  final CoverJob? activeJob;
  final Future<void> Function(int pitchShift, String reverbPreset) onResynthesize;

  const CoverPlayerScreen({
    super.key,
    required this.api,
    required this.activeJob,
    required this.onResynthesize,
  });

  @override
  State<CoverPlayerScreen> createState() => _CoverPlayerScreenState();
}

class _CoverPlayerScreenState extends State<CoverPlayerScreen> {
  bool _isPlaying = false;
  bool _useAiVocal = true;
  double _vocalGain = 1.0;
  double _instGain = 0.85;
  int _pitchShift = 0;
  String _reverbPreset = 'studio';
  String? _loadedJobId;
  String? _watermarkResult;

  @override
  void didUpdateWidget(covariant CoverPlayerScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    final job = widget.activeJob;
    if (job != null &&
        job.status == 'completed' &&
        job.id != _loadedJobId &&
        job.aiVocalUrl != null &&
        job.origVocalUrl != null &&
        job.instrumentalUrl != null) {
      _loadedJobId = job.id;
      _pitchShift = job.pitchShiftSemitones;
      _reverbPreset = job.reverbPreset;
      NativeAudioBridge.loadDualTracks(
        aiVocalUrl: widget.api.resolveMediaUrl(job.aiVocalUrl!),
        origVocalUrl: widget.api.resolveMediaUrl(job.origVocalUrl!),
        instrumentalUrl: widget.api.resolveMediaUrl(job.instrumentalUrl!),
      );
    }
  }

  Future<void> _togglePlay() async {
    if (_isPlaying) {
      await NativeAudioBridge.pauseDualTracks();
    } else {
      await NativeAudioBridge.playDualTracks();
    }
    setState(() => _isPlaying = !_isPlaying);
  }

  Future<void> _switchVocal(bool useAi) async {
    setState(() => _useAiVocal = useAi);
    await NativeAudioBridge.setActiveVocal(useAiVocal: useAi);
  }

  Future<void> _updateMix() async {
    await NativeAudioBridge.setMixVolumes(
      vocalGain: _vocalGain,
      instrumentalGain: _instGain,
    );
  }

  Future<void> _verifyWatermark() async {
    final job = widget.activeJob;
    if (job == null) return;
    final res = await widget.api.verifyWatermark(job.id);
    setState(() {
      _watermarkResult = '${res["notice"]} (Z=${res["z_score"]})';
    });
  }

  @override
  Widget build(BuildContext context) {
    final job = widget.activeJob;
    if (job == null) {
      return const Center(
        child: Padding(
          padding: EdgeInsets.all(24),
          child: Text('请先在「曲库试唱」选择一首歌曲并生成你的 AI 翻唱试听。'),
        ),
      );
    }

    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  job.songTitle ?? 'AI 试唱作品',
                  style: const TextStyle(
                      fontSize: 20, fontWeight: FontWeight.bold),
                ),
                const SizedBox(height: 4),
                Text(
                  '声纹：${job.voiceName ?? job.voiceProfileId} · 变调 ${job.pitchShiftSemitones >= 0 ? "+${job.pitchShiftSemitones}" : "${job.pitchShiftSemitones}"} 半音 · 混响 ${job.reverbPreset.toUpperCase()}',
                  style: const TextStyle(fontSize: 12, color: Colors.white70),
                ),
                const SizedBox(height: 12),
                if (job.status != 'completed') ...[
                  LinearProgressIndicator(value: job.progressPct / 100.0),
                  const SizedBox(height: 8),
                  Text('${job.stageMessage} (${job.progressPct}%)'),
                ] else ...[
                  SegmentedButton<bool>(
                    segments: const [
                      ButtonSegment(value: true, label: Text('我的 AI 声线')),
                      ButtonSegment(value: false, label: Text('原唱对比')),
                    ],
                    selected: {_useAiVocal},
                    onSelectionChanged: (s) => _switchVocal(s.first),
                  ),
                  const SizedBox(height: 16),
                  Center(
                    child: FilledButton.icon(
                      onPressed: _togglePlay,
                      icon: Icon(_isPlaying ? Icons.pause : Icons.play_arrow),
                      label: Text(_isPlaying ? '暂停试听' : '双轨同步播放'),
                    ),
                  ),
                  const SizedBox(height: 16),
                  Text('人声音量 ${(100 * _vocalGain).round()}%'),
                  Slider(
                    value: _vocalGain,
                    min: 0.0,
                    max: 1.5,
                    onChanged: (v) {
                      setState(() => _vocalGain = v);
                      _updateMix();
                    },
                  ),
                  Text('伴奏音量 ${(100 * _instGain).round()}%'),
                  Slider(
                    value: _instGain,
                    min: 0.0,
                    max: 1.5,
                    onChanged: (v) {
                      setState(() => _instGain = v);
                      _updateMix();
                    },
                  ),
                  const Divider(),
                  Text('升降调重算：${_pitchShift >= 0 ? "+$_pitchShift" : "$_pitchShift"} 半音'),
                  Slider(
                    value: _pitchShift.toDouble(),
                    min: -6,
                    max: 6,
                    divisions: 12,
                    label: '$_pitchShift 半音',
                    onChanged: (v) => setState(() => _pitchShift = v.round()),
                  ),
                  Wrap(
                    spacing: 8,
                    children: ['dry', 'studio', 'ktv', 'livehouse'].map((p) {
                      return ChoiceChip(
                        label: Text(p.toUpperCase()),
                        selected: _reverbPreset == p,
                        onSelected: (_) {
                          setState(() => _reverbPreset = p);
                          NativeAudioBridge.setReverbPreset(p);
                        },
                      );
                    }).toList(),
                  ),
                  const SizedBox(height: 12),
                  Row(
                    children: [
                      Expanded(
                        child: FilledButton.tonal(
                          onPressed: () =>
                              widget.onResynthesize(_pitchShift, _reverbPreset),
                          child: const Text('应用参数重新合成'),
                        ),
                      ),
                      const SizedBox(width: 8),
                      OutlinedButton(
                        onPressed: _verifyWatermark,
                        child: const Text('核验 AI 水印'),
                      ),
                    ],
                  ),
                  if (_watermarkResult != null) ...[
                    const SizedBox(height: 8),
                    Text(
                      _watermarkResult!,
                      style: const TextStyle(
                          fontSize: 12, color: Colors.tealAccent),
                    ),
                  ],
                ],
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        if (job.lyrics.isNotEmpty)
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text('同步歌词参考',
                      style: TextStyle(fontWeight: FontWeight.bold)),
                  const SizedBox(height: 8),
                  ...job.lyrics.map((l) => Padding(
                        padding: const EdgeInsets.symmetric(vertical: 4),
                        child: Text(l.text,
                            style: const TextStyle(color: Colors.white70)),
                      )),
                ],
              ),
            ),
          ),
      ],
    );
  }
}
