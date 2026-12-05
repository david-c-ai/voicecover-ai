class LivenessChallenge {
  final String challengeId;
  final String promptText;
  final String verificationCode;
  final List<String> recommendedScripts;

  LivenessChallenge({
    required this.challengeId,
    required this.promptText,
    required this.verificationCode,
    required this.recommendedScripts,
  });

  factory LivenessChallenge.fromJson(Map<String, dynamic> json) =>
      LivenessChallenge(
        challengeId: json['challenge_id'] as String,
        promptText: json['prompt_text'] as String,
        verificationCode: json['verification_code'] as String,
        recommendedScripts: (json['recommended_scripts'] as List<dynamic>)
            .map((e) => e.toString())
            .toList(),
      );
}

class VoiceProfile {
  final String id;
  final String name;
  final String mode;
  final String status;
  final double f0MedianHz;
  final String vocalRange;
  final String voiceRegisterTag;
  final double snrDb;
  final double activeVoiceSec;
  final bool livenessVerified;

  VoiceProfile({
    required this.id,
    required this.name,
    required this.mode,
    required this.status,
    required this.f0MedianHz,
    required this.vocalRange,
    required this.voiceRegisterTag,
    required this.snrDb,
    required this.activeVoiceSec,
    required this.livenessVerified,
  });

  factory VoiceProfile.fromJson(Map<String, dynamic> json) => VoiceProfile(
        id: json['id'] as String,
        name: json['name'] as String,
        mode: json['mode'] as String,
        status: json['status'] as String,
        f0MedianHz: (json['f0_median_hz'] as num).toDouble(),
        vocalRange: json['vocal_range'] as String,
        voiceRegisterTag: json['voice_register_tag'] as String,
        snrDb: (json['snr_db'] as num).toDouble(),
        activeVoiceSec: (json['active_voice_sec'] as num).toDouble(),
        livenessVerified: json['liveness_verified'] as bool? ?? false,
      );
}

class LyricLine {
  final double time;
  final String text;

  LyricLine({required this.time, required this.text});

  factory LyricLine.fromJson(Map<String, dynamic> json) => LyricLine(
        time: (json['time'] as num).toDouble(),
        text: json['text'] as String,
      );
}

class SongTrack {
  final String id;
  final String title;
  final String artist;
  final String genre;
  final String language;
  final String sourceType;
  final int durationSec;
  final String vocalRange;
  final int? matchScore;
  final int? recommendedPitchShift;
  final List<LyricLine> lyrics;

  SongTrack({
    required this.id,
    required this.title,
    required this.artist,
    required this.genre,
    required this.language,
    required this.sourceType,
    required this.durationSec,
    required this.vocalRange,
    required this.lyrics,
    this.matchScore,
    this.recommendedPitchShift,
  });

  factory SongTrack.fromJson(Map<String, dynamic> json) => SongTrack(
        id: json['id'] as String,
        title: json['title'] as String,
        artist: json['artist'] as String,
        genre: json['genre'] as String,
        language: json['language'] as String,
        sourceType: json['source_type'] as String,
        durationSec: (json['duration_sec'] as num).toInt(),
        vocalRange: json['vocal_range'] as String,
        matchScore: (json['match_score'] as num?)?.toInt(),
        recommendedPitchShift:
            (json['recommended_pitch_shift'] as num?)?.toInt(),
        lyrics: ((json['lyrics'] as List<dynamic>?) ?? [])
            .map((e) => LyricLine.fromJson(e as Map<String, dynamic>))
            .toList(),
      );
}

class CoverJob {
  final String id;
  final String voiceProfileId;
  final String songTrackId;
  final String? songTitle;
  final String? voiceName;
  final String jobScope;
  final int pitchShiftSemitones;
  final String reverbPreset;
  final String status;
  final String stageMessage;
  final int progressPct;
  final String engineUsed;
  final bool watermarked;
  final String? aiVocalUrl;
  final String? origVocalUrl;
  final String? instrumentalUrl;
  final String? mixedAudioUrl;
  final List<LyricLine> lyrics;

  CoverJob({
    required this.id,
    required this.voiceProfileId,
    required this.songTrackId,
    required this.jobScope,
    required this.pitchShiftSemitones,
    required this.reverbPreset,
    required this.status,
    required this.stageMessage,
    required this.progressPct,
    required this.engineUsed,
    required this.watermarked,
    required this.lyrics,
    this.songTitle,
    this.voiceName,
    this.aiVocalUrl,
    this.origVocalUrl,
    this.instrumentalUrl,
    this.mixedAudioUrl,
  });

  factory CoverJob.fromJson(Map<String, dynamic> json) => CoverJob(
        id: json['id'] as String,
        voiceProfileId: json['voice_profile_id'] as String,
        songTrackId: json['song_track_id'] as String,
        songTitle: json['song_title'] as String?,
        voiceName: json['voice_name'] as String?,
        jobScope: json['job_scope'] as String,
        pitchShiftSemitones: (json['pitch_shift_semitones'] as num).toInt(),
        reverbPreset: json['reverb_preset'] as String,
        status: json['status'] as String,
        stageMessage: json['stage_message'] as String,
        progressPct: (json['progress_pct'] as num).toInt(),
        engineUsed: json['engine_used'] as String? ?? '',
        watermarked: json['watermarked'] as bool? ?? true,
        aiVocalUrl: json['ai_vocal_url'] as String?,
        origVocalUrl: json['orig_vocal_url'] as String?,
        instrumentalUrl: json['instrumental_url'] as String?,
        mixedAudioUrl: json['mixed_audio_url'] as String?,
        lyrics: ((json['lyrics'] as List<dynamic>?) ?? [])
            .map((e) => LyricLine.fromJson(e as Map<String, dynamic>))
            .toList(),
      );
}
