import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:path_provider/path_provider.dart';
import 'package:permission_handler/permission_handler.dart';

import '../../core/api_client.dart';
import '../../core/models.dart';
import '../../core/native_audio_bridge.dart';

class VoiceCloneScreen extends StatefulWidget {
  final VoiceCoverApiClient api;
  final List<VoiceProfile> voices;
  final VoiceProfile? selectedVoice;
  final ValueChanged<VoiceProfile?> onVoiceSelected;
  final Future<void> Function() onRefreshVoices;

  const VoiceCloneScreen({
    super.key,
    required this.api,
    required this.voices,
    required this.selectedVoice,
    required this.onVoiceSelected,
    required this.onRefreshVoices,
  });

  @override
  State<VoiceCloneScreen> createState() => _VoiceCloneScreenState();
}

class _VoiceCloneScreenState extends State<VoiceCloneScreen> {
  final TextEditingController _nameCtrl = TextEditingController(text: '我的专属声线');
  LivenessChallenge? _challenge;
  String _mode = 'zero_shot';
  bool _deleteRawAfter = false;
  bool _isRecording = false;
  bool _isUploading = false;
  int _recordSec = 0;
  double _rmsDb = -60.0;
  bool _clipping = false;
  String? _recordedPath;
  Timer? _timer;
  StreamSubscription<Map<String, dynamic>>? _meterSub;

  @override
  void initState() {
    super.initState();
    _loadChallenge();
  }

  @override
  void dispose() {
    _timer?.cancel();
    _meterSub?.cancel();
    _nameCtrl.dispose();
    super.dispose();
  }

  Future<void> _loadChallenge() async {
    try {
      final c = await widget.api.createLivenessChallenge();
      if (mounted) setState(() => _challenge = c);
    } catch (_) {}
  }

  Future<void> _toggleRecord() async {
    if (_isRecording) {
      _timer?.cancel();
      await _meterSub?.cancel();
      final path = await NativeAudioBridge.stopRecording();
      setState(() {
        _isRecording = false;
        _recordedPath = path;
      });
      return;
    }

    final status = await Permission.microphone.request();
    if (!status.isGranted) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('请授予定位/麦克风录音权限以采集个人声纹')),
        );
      }
      return;
    }

    final dir = await getTemporaryDirectory();
    final outPath =
        '${dir.path}/voice_${DateTime.now().millisecondsSinceEpoch}.wav';
    await NativeAudioBridge.startRecording(outputPath: outPath, sampleRate: 48000);
    _meterSub = NativeAudioBridge.levelStream.listen((evt) {
      if (!mounted) return;
      setState(() {
        _rmsDb = (evt['rmsDb'] as num?)?.toDouble() ?? -60.0;
        _clipping = evt['clipping'] as bool? ?? false;
      });
    });

    setState(() {
      _isRecording = true;
      _recordSec = 0;
      _recordedPath = null;
    });
    _timer = Timer.periodic(const Duration(seconds: 1), (_) {
      if (mounted) setState(() => _recordSec++);
    });
  }

  Future<void> _submitVoice() async {
    if (_recordedPath == null || !File(_recordedPath!).existsSync()) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('请先录制一段 15 秒以上的清唱或朗读人声')),
      );
      return;
    }
    setState(() => _isUploading = true);
    try {
      final res = await widget.api.uploadVoice(
        audioFile: File(_recordedPath!),
        name: _nameCtrl.text.trim().isEmpty ? '我的专属声线' : _nameCtrl.text.trim(),
        mode: _mode,
        challengeId: _challenge?.challengeId,
        deleteRawAfterModeling: _deleteRawAfter,
      );
      await widget.onRefreshVoices();
      final created = VoiceProfile.fromJson(res['voice'] as Map<String, dynamic>);
      widget.onVoiceSelected(created);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              '声纹「${created.name}」建模成功 · 音域 ${created.vocalRange} (${created.voiceRegisterTag})',
            ),
          ),
        );
      }
      await _loadChallenge();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('建模失败: $e')));
      }
    } finally {
      if (mounted) setState(() => _isUploading = false);
    }
  }

  Future<void> _deleteVoice(VoiceProfile voice) async {
    await widget.api.deleteVoice(voice.id);
    if (widget.selectedVoice?.id == voice.id) {
      widget.onVoiceSelected(null);
    }
    await widget.onRefreshVoices();
  }

  @override
  Widget build(BuildContext context) {
    final levelNorm = ((_rmsDb + 60.0) / 60.0).clamp(0.0, 1.0);
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  '声音克隆舱 · 活体声纹采集',
                  style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
                ),
                const SizedBox(height: 8),
                if (_challenge != null)
                  Container(
                    width: double.infinity,
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: Colors.deepPurple.withOpacity(0.18),
                      borderRadius: BorderRadius.circular(12),
                      border: Border.all(color: Colors.deepPurpleAccent),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Text(
                          '请清晰朗读以下防伪授权口令（随后可清唱一段旋律）：',
                          style: TextStyle(fontSize: 12, color: Colors.white70),
                        ),
                        const SizedBox(height: 6),
                        Text(
                          _challenge!.promptText,
                          style: const TextStyle(
                            fontSize: 15,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ],
                    ),
                  ),
                const SizedBox(height: 12),
                TextField(
                  controller: _nameCtrl,
                  decoration: const InputDecoration(
                    labelText: '声纹档案名称',
                    border: OutlineInputBorder(),
                    isDense: true,
                  ),
                ),
                const SizedBox(height: 12),
                SegmentedButton<String>(
                  segments: const [
                    ButtonSegment(
                      value: 'zero_shot',
                      label: Text('极速模式 (15-30s)'),
                    ),
                    ButtonSegment(
                      value: 'fine_tuned',
                      label: Text('高保真精调 (1-3min)'),
                    ),
                  ],
                  selected: {_mode},
                  onSelectionChanged: (s) => setState(() => _mode = s.first),
                ),
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('建模后自动销毁原始录音（隐私优先）'),
                  value: _deleteRawAfter,
                  onChanged: (v) => setState(() => _deleteRawAfter = v),
                ),
                const SizedBox(height: 8),
                LinearProgressIndicator(
                  value: _isRecording ? levelNorm : 0.0,
                  minHeight: 8,
                  color: _clipping ? Colors.redAccent : Colors.tealAccent,
                ),
                const SizedBox(height: 6),
                Text(
                  _isRecording
                      ? '录音中 ${_recordSec}s · 电平 ${_rmsDb.toStringAsFixed(1)} dBFS${_clipping ? " ⚠️ 爆音" : ""}'
                      : (_recordedPath != null
                          ? '已完成录制 (${_recordSec}s)，可提交声纹建模'
                          : '建议在安静环境佩戴耳机录制 15~30 秒'),
                  style: const TextStyle(fontSize: 12, color: Colors.white70),
                ),
                const SizedBox(height: 14),
                Row(
                  children: [
                    Expanded(
                      child: FilledButton.icon(
                        onPressed: _toggleRecord,
                        icon: Icon(_isRecording ? Icons.stop : Icons.mic),
                        label: Text(_isRecording ? '停止录音' : '开始录音'),
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: FilledButton.tonalIcon(
                        onPressed: _isUploading ? null : _submitVoice,
                        icon: const Icon(Icons.auto_awesome),
                        label: Text(_isUploading ? '建模中...' : '生成我的声纹'),
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),
        const Text(
          '我的个人声纹库',
          style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold),
        ),
        const SizedBox(height: 8),
        if (widget.voices.isEmpty)
          const Card(
            child: Padding(
              padding: EdgeInsets.all(20),
              child: Text('暂无声纹模型，先在上方录制你的第一份专属声纹吧。'),
            ),
          )
        else
          ...widget.voices.map((v) {
            final selected = widget.selectedVoice?.id == v.id;
            return Card(
              color: selected ? Colors.deepPurple.withOpacity(0.28) : null,
              child: ListTile(
                onTap: () => widget.onVoiceSelected(v),
                leading: CircleAvatar(
                  child: Icon(selected ? Icons.check : Icons.record_voice_over),
                ),
                title: Text('${v.name} · ${v.voiceRegisterTag}'),
                subtitle: Text(
                  '音域 ${v.vocalRange} · ${v.mode == "zero_shot" ? "极速版" : "精调版"} · SNR ${v.snrDb.toStringAsFixed(1)} dB',
                ),
                trailing: IconButton(
                  icon: const Icon(Icons.delete_outline, color: Colors.redAccent),
                  tooltip: '彻底删除声纹与原始录音',
                  onPressed: () => _deleteVoice(v),
                ),
              ),
            );
          }),
      ],
    );
  }
}
