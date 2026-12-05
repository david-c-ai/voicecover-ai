import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:web_socket_channel/web_socket_channel.dart';

import 'models.dart';

class VoiceCoverApiClient {
  String baseUrl;

  VoiceCoverApiClient({
    String? baseUrl,
  }) : baseUrl = _normalizeBaseUrl(
          baseUrl ??
              const String.fromEnvironment(
                'API_BASE_URL',
                defaultValue: 'http://10.0.2.2:8000',
              ),
        );

  static String _normalizeBaseUrl(String raw) {
    final trimmed = raw.trim();
    if (trimmed.isEmpty) return 'http://10.0.2.2:8000';
    return trimmed.endsWith('/')
        ? trimmed.substring(0, trimmed.length - 1)
        : trimmed;
  }

  void updateBaseUrl(String newUrl) {
    baseUrl = _normalizeBaseUrl(newUrl);
  }

  Future<bool> checkHealth() async {
    try {
      final res = await http
          .get(Uri.parse('$baseUrl/health'))
          .timeout(const Duration(seconds: 5));
      return res.statusCode == 200;
    } catch (_) {
      return false;
    }
  }

  String resolveMediaUrl(String relativeOrAbs) {
    if (relativeOrAbs.startsWith('http://') ||
        relativeOrAbs.startsWith('https://')) {
      return relativeOrAbs;
    }
    return '$baseUrl$relativeOrAbs';
  }

  Future<LivenessChallenge> createLivenessChallenge() async {
    final res = await http
        .post(Uri.parse('$baseUrl/api/v1/voices/liveness-challenge'));
    if (res.statusCode >= 300) {
      throw Exception('获取活体口令失败: ${res.body}');
    }
    return LivenessChallenge.fromJson(jsonDecode(res.body));
  }

  Future<List<VoiceProfile>> listVoices() async {
    final res = await http.get(Uri.parse('$baseUrl/api/v1/voices'));
    if (res.statusCode >= 300) {
      throw Exception('加载声纹列表失败: ${res.body}');
    }
    final data = jsonDecode(res.body) as List<dynamic>;
    return data
        .map((e) => VoiceProfile.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<Map<String, dynamic>> uploadVoice({
    required File audioFile,
    required String name,
    required String mode,
    String? challengeId,
    bool deleteRawAfterModeling = false,
  }) async {
    final req = http.MultipartRequest('POST', Uri.parse('$baseUrl/api/v1/voices'))
      ..fields['name'] = name
      ..fields['mode'] = mode
      ..fields['delete_raw_after_modeling'] = deleteRawAfterModeling.toString()
      ..files.add(await http.MultipartFile.fromPath('file', audioFile.path));
    if (challengeId != null) {
      req.fields['challenge_id'] = challengeId;
    }
    final streamed = await req.send();
    final body = await streamed.stream.bytesToString();
    if (streamed.statusCode >= 300) {
      throw Exception('声纹建模失败: $body');
    }
    return jsonDecode(body) as Map<String, dynamic>;
  }

  Future<void> deleteVoice(String voiceId) async {
    final res = await http.delete(Uri.parse('$baseUrl/api/v1/voices/$voiceId'));
    if (res.statusCode >= 300) {
      throw Exception('删除声纹失败: ${res.body}');
    }
  }

  Future<List<SongTrack>> listSongs({String? recommendedForVoice}) async {
    final uri = Uri.parse('$baseUrl/api/v1/songs').replace(
      queryParameters: recommendedForVoice != null
          ? {'recommended_for_voice': recommendedForVoice}
          : null,
    );
    final res = await http.get(uri);
    if (res.statusCode >= 300) {
      throw Exception('获取曲库失败: ${res.body}');
    }
    final data = jsonDecode(res.body) as List<dynamic>;
    return data
        .map((e) => SongTrack.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<SongTrack> importSong({
    required File audioFile,
    required String title,
  }) async {
    final req =
        http.MultipartRequest('POST', Uri.parse('$baseUrl/api/v1/songs/import'))
          ..fields['title'] = title
          ..files.add(await http.MultipartFile.fromPath('file', audioFile.path));
    final streamed = await req.send();
    final body = await streamed.stream.bytesToString();
    if (streamed.statusCode >= 300) {
      throw Exception('导入音频失败: $body');
    }
    return SongTrack.fromJson(jsonDecode(body) as Map<String, dynamic>);
  }

  Future<CoverJob> createCoverJob({
    required String voiceProfileId,
    required String songTrackId,
    String jobScope = 'chorus_preview',
    int? pitchShiftSemitones,
    String reverbPreset = 'studio',
  }) async {
    final res = await http.post(
      Uri.parse('$baseUrl/api/v1/covers'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({
        'voice_profile_id': voiceProfileId,
        'song_track_id': songTrackId,
        'job_scope': jobScope,
        'pitch_shift_semitones': pitchShiftSemitones,
        'reverb_preset': reverbPreset,
      }),
    );
    if (res.statusCode >= 300) {
      throw Exception('创建翻唱任务失败: ${res.body}');
    }
    return CoverJob.fromJson(jsonDecode(res.body) as Map<String, dynamic>);
  }

  Future<CoverJob> getCoverJob(String jobId) async {
    final res = await http.get(Uri.parse('$baseUrl/api/v1/covers/$jobId'));
    if (res.statusCode >= 300) {
      throw Exception('查询任务失败: ${res.body}');
    }
    return CoverJob.fromJson(jsonDecode(res.body) as Map<String, dynamic>);
  }

  Future<Map<String, dynamic>> verifyWatermark(String jobId) async {
    final res = await http
        .post(Uri.parse('$baseUrl/api/v1/covers/$jobId/verify-watermark'));
    if (res.statusCode >= 300) {
      throw Exception('水印核验失败: ${res.body}');
    }
    return jsonDecode(res.body) as Map<String, dynamic>;
  }

  Stream<Map<String, dynamic>> watchJobProgress(String jobId) {
    final wsBase = baseUrl
        .replaceFirst('https://', 'wss://')
        .replaceFirst('http://', 'ws://');
    final channel =
        WebSocketChannel.connect(Uri.parse('$wsBase/api/v1/jobs/$jobId/stream'));
    return channel.stream.map((event) =>
        jsonDecode(event.toString()) as Map<String, dynamic>);
  }
}
