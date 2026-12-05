import 'dart:async';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'core/api_client.dart';
import 'core/models.dart';
import 'features/cover_player/cover_player_screen.dart';
import 'features/song_catalog/song_catalog_screen.dart';
import 'features/voice_clone/voice_clone_screen.dart';

void main() {
  runApp(const VoiceCoverApp());
}

class VoiceCoverApp extends StatelessWidget {
  const VoiceCoverApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'VoiceCover AI',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        useMaterial3: true,
        brightness: Brightness.dark,
        colorSchemeSeed: const Color(0xFF7C4DFF),
      ),
      home: const HomeShell(),
    );
  }
}

class HomeShell extends StatefulWidget {
  const HomeShell({super.key});

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  static const _prefKeyApiUrl = 'voicecover_api_base_url';

  final VoiceCoverApiClient _api = VoiceCoverApiClient();
  int _tabIndex = 0;
  bool _serverConnected = false;
  List<VoiceProfile> _voices = [];
  VoiceProfile? _selectedVoice;
  List<SongTrack> _songs = [];
  CoverJob? _activeJob;
  StreamSubscription<Map<String, dynamic>>? _jobSub;

  @override
  void initState() {
    super.initState();
    _bootstrap();
  }

  @override
  void dispose() {
    _jobSub?.cancel();
    super.dispose();
  }

  Future<void> _bootstrap() async {
    final prefs = await SharedPreferences.getInstance();
    final savedUrl = prefs.getString(_prefKeyApiUrl);
    if (savedUrl != null && savedUrl.isNotEmpty) {
      _api.updateBaseUrl(savedUrl);
    }
    final ok = await _api.checkHealth();
    if (mounted) setState(() => _serverConnected = ok);
    await _refreshVoices();
    await _refreshSongs();
  }

  Future<void> _openServerSettings() async {
    final ctrl = TextEditingController(text: _api.baseUrl);
    final saved = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('后端服务器地址设置'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              '真机调试请填写电脑局域网地址（如 http://192.168.1.100:8000）或云服务器地址：',
              style: TextStyle(fontSize: 12, color: Colors.white70),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: ctrl,
              decoration: const InputDecoration(
                labelText: 'API Base URL',
                hintText: 'http://192.168.1.100:8000',
                border: OutlineInputBorder(),
              ),
              keyboardType: TextInputType.url,
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, ctrl.text.trim()),
            child: const Text('保存并连接'),
          ),
        ],
      ),
    );
    ctrl.dispose();
    if (saved == null || saved.isEmpty) return;

    _api.updateBaseUrl(saved);
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_prefKeyApiUrl, _api.baseUrl);
    final ok = await _api.checkHealth();
    if (!mounted) return;
    setState(() => _serverConnected = ok);
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(
          ok ? '已连接到 ${_api.baseUrl}' : '无法连接到 ${_api.baseUrl}，请检查网络或后端是否启动',
        ),
      ),
    );
    if (ok) {
      await _refreshVoices();
      await _refreshSongs();
    }
  }

  Future<void> _refreshVoices() async {
    try {
      final list = await _api.listVoices();
      if (!mounted) return;
      setState(() {
        _voices = list;
        if (_selectedVoice == null && list.isNotEmpty) {
          _selectedVoice = list.first;
        }
      });
    } catch (_) {}
  }

  Future<void> _refreshSongs() async {
    try {
      final list = await _api.listSongs(
        recommendedForVoice: _selectedVoice?.id,
      );
      if (mounted) setState(() => _songs = list);
    } catch (_) {}
  }

  Future<void> _startCover(
    SongTrack song,
    String scope, {
    int? pitchShift,
    String reverbPreset = 'studio',
  }) async {
    final voice = _selectedVoice;
    if (voice == null) return;
    final created = await _api.createCoverJob(
      voiceProfileId: voice.id,
      songTrackId: song.id,
      jobScope: scope,
      pitchShiftSemitones: pitchShift,
      reverbPreset: reverbPreset,
    );
    setState(() {
      _activeJob = created;
      _tabIndex = 2;
    });

    await _jobSub?.cancel();
    _jobSub = _api.watchJobProgress(created.id).listen((event) async {
      final refreshed = await _api.getCoverJob(created.id);
      if (mounted) setState(() => _activeJob = refreshed);
    });
  }

  @override
  Widget build(BuildContext context) {
    final pages = [
      VoiceCloneScreen(
        api: _api,
        voices: _voices,
        selectedVoice: _selectedVoice,
        onVoiceSelected: (v) {
          setState(() => _selectedVoice = v);
          _refreshSongs();
        },
        onRefreshVoices: _refreshVoices,
      ),
      SongCatalogScreen(
        api: _api,
        selectedVoice: _selectedVoice,
        songs: _songs,
        onRefreshSongs: _refreshSongs,
        onStartCover: (song, scope) => _startCover(song, scope),
      ),
      CoverPlayerScreen(
        api: _api,
        activeJob: _activeJob,
        onResynthesize: (shift, reverb) async {
          if (_activeJob == null) return;
          final song = _songs.firstWhere(
            (s) => s.id == _activeJob!.songTrackId,
            orElse: () => _songs.first,
          );
          await _startCover(
            song,
            _activeJob!.jobScope,
            pitchShift: shift,
            reverbPreset: reverb,
          );
        },
      ),
    ];

    return Scaffold(
      appBar: AppBar(
        title: const Text('VoiceCover AI · 声纹试唱'),
        actions: [
          IconButton(
            tooltip: _serverConnected ? '已连接服务器（点击修改）' : '未连接服务器（点击配置）',
            icon: Icon(
              _serverConnected ? Icons.cloud_done : Icons.cloud_off,
              color: _serverConnected ? Colors.tealAccent : Colors.orangeAccent,
            ),
            onPressed: _openServerSettings,
          ),
        ],
      ),
      body: IndexedStack(index: _tabIndex, children: pages),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _tabIndex,
        onDestinationSelected: (idx) => setState(() => _tabIndex = idx),
        destinations: const [
          NavigationDestination(icon: Icon(Icons.mic), label: '声音克隆舱'),
          NavigationDestination(icon: Icon(Icons.library_music), label: '曲库试唱'),
          NavigationDestination(icon: Icon(Icons.equalizer), label: 'AI 试听台'),
        ],
      ),
    );
  }
}
