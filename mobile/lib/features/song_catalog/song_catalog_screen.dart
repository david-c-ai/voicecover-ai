import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../../core/api_client.dart';
import '../../core/models.dart';

class SongCatalogScreen extends StatefulWidget {
  final VoiceCoverApiClient api;
  final VoiceProfile? selectedVoice;
  final List<SongTrack> songs;
  final Future<void> Function() onRefreshSongs;
  final Future<void> Function(SongTrack song, String scope) onStartCover;

  const SongCatalogScreen({
    super.key,
    required this.api,
    required this.selectedVoice,
    required this.songs,
    required this.onRefreshSongs,
    required this.onStartCover,
  });

  @override
  State<SongCatalogScreen> createState() => _SongCatalogScreenState();
}

class _SongCatalogScreenState extends State<SongCatalogScreen> {
  bool _importing = false;

  Future<void> _pickAndImport() async {
    final result = await FilePicker.platform.pickFiles(type: FileType.audio);
    if (result == null || result.files.single.path == null) return;
    final file = File(result.files.single.path!);
    setState(() => _importing = true);
    try {
      final song = await widget.api.importSong(
        audioFile: file,
        title: result.files.single.name,
      );
      await widget.onRefreshSongs();
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('已导入并完成人声分离：「${song.title}」')),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('导入失败: $e')));
      }
    } finally {
      if (mounted) setState(() => _importing = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text(
                        '当前试唱声纹',
                        style: TextStyle(fontSize: 12, color: Colors.white60),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        widget.selectedVoice == null
                            ? '未选择声纹（请先在声音克隆舱录制）'
                            : '${widget.selectedVoice!.name} (${widget.selectedVoice!.vocalRange})',
                        style: const TextStyle(
                            fontSize: 15, fontWeight: FontWeight.bold),
                      ),
                    ],
                  ),
                ),
                FilledButton.tonalIcon(
                  onPressed: _importing ? null : _pickAndImport,
                  icon: const Icon(Icons.upload_file),
                  label: Text(_importing ? '分离中...' : '导入本地歌曲'),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        ...widget.songs.map((song) {
          final shift = song.recommendedPitchShift ?? 0;
          final shiftLabel =
              shift == 0 ? '原调最合适' : '建议 ${shift > 0 ? "+$shift" : "$shift"} 半音';
          return Card(
            margin: const EdgeInsets.only(bottom: 12),
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          song.title,
                          style: const TextStyle(
                            fontSize: 16,
                            fontWeight: FontWeight.bold,
                          ),
                        ),
                      ),
                      if (song.matchScore != null)
                        Chip(
                          label: Text('音域匹配 ${song.matchScore}%'),
                          visualDensity: VisualDensity.compact,
                        ),
                    ],
                  ),
                  const SizedBox(height: 4),
                  Text(
                    '${song.artist} · ${song.genre} · 原唱音域 ${song.vocalRange} · $shiftLabel',
                    style: const TextStyle(fontSize: 12, color: Colors.white70),
                  ),
                  const SizedBox(height: 12),
                  Row(
                    children: [
                      Expanded(
                        child: FilledButton.icon(
                          onPressed: widget.selectedVoice == null
                              ? null
                              : () => widget.onStartCover(song, 'chorus_preview'),
                          icon: const Icon(Icons.flash_on),
                          label: const Text('试听 30s 副歌'),
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: OutlinedButton.icon(
                          onPressed: widget.selectedVoice == null
                              ? null
                              : () => widget.onStartCover(song, 'full_song'),
                          icon: const Icon(Icons.music_note),
                          label: const Text('生成完整版'),
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          );
        }),
      ],
    );
  }
}
