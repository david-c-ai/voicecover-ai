package com.voicecover.voicecover_ai

import android.annotation.SuppressLint
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaPlayer
import android.media.MediaRecorder
import android.os.Build
import android.os.Handler
import android.os.Looper
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.EventChannel
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.concurrent.thread
import kotlin.math.abs
import kotlin.math.log10
import kotlin.math.sqrt

/**
 * Android Native Audio Engine for VoiceCover AI:
 * - 48kHz 16-bit PCM WAV recording with real-time RMS dBFS & clipping telemetry
 * - Synchronized 3-player dual-track mixer (AI vocal / Original vocal / Instrumental)
 *   supporting 0ms AB vocal switching and independent gain sliders.
 */
class VoiceCoverAudioPlugin(messenger: BinaryMessenger) :
    MethodChannel.MethodCallHandler, EventChannel.StreamHandler {

    private val methodChannel = MethodChannel(messenger, "com.voicecover.ai/audio")
    private val meterChannel = EventChannel(messenger, "com.voicecover.ai/audio_meter")
    private val mainHandler = Handler(Looper.getMainLooper())

    private var meterSink: EventChannel.EventSink? = null
    private var audioRecord: AudioRecord? = null
    @Volatile private var recording = false
    private var recordPath: String = ""
    private var recordSampleRate: Int = 48000
    private var pcmBuffer = ByteArrayOutputStream()

    private var aiPlayer: MediaPlayer? = null
    private var origPlayer: MediaPlayer? = null
    private var instPlayer: MediaPlayer? = null
    private var useAiVocal: Boolean = true
    private var vocalGain: Float = 1.0f
    private var instGain: Float = 0.85f

    init {
        methodChannel.setMethodCallHandler(this)
        meterChannel.setStreamHandler(this)
    }

    override fun onListen(arguments: Any?, events: EventChannel.EventSink?) {
        meterSink = events
    }

    override fun onCancel(arguments: Any?) {
        meterSink = null
    }

    override fun onMethodCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "startRecording" -> {
                val path = call.argument<String>("outputPath") ?: ""
                val sr = call.argument<Int>("sampleRate") ?: 48000
                startRecording(path, sr)
                result.success(path)
            }
            "stopRecording" -> {
                val saved = stopRecording()
                result.success(saved)
            }
            "loadDualTracks" -> {
                val aiUrl = call.argument<String>("aiVocalUrl") ?: ""
                val origUrl = call.argument<String>("origVocalUrl") ?: ""
                val instUrl = call.argument<String>("instrumentalUrl") ?: ""
                thread(name = "VoiceCoverTrackLoader") {
                    try {
                        loadDualTracks(aiUrl, origUrl, instUrl)
                        mainHandler.post { result.success(null) }
                    } catch (e: Exception) {
                        mainHandler.post {
                            result.error("LOAD_TRACKS_FAILED", e.message, null)
                        }
                    }
                }
            }
            "playDualTracks" -> {
                aiPlayer?.start()
                origPlayer?.start()
                instPlayer?.start()
                result.success(null)
            }
            "pauseDualTracks" -> {
                aiPlayer?.pause()
                origPlayer?.pause()
                instPlayer?.pause()
                result.success(null)
            }
            "stopDualTracks" -> {
                releasePlayers()
                result.success(null)
            }
            "setActiveVocal" -> {
                useAiVocal = call.argument<Boolean>("useAiVocal") ?: true
                applyVolumes()
                result.success(null)
            }
            "setMixVolumes" -> {
                vocalGain = (call.argument<Double>("vocalGain") ?: 1.0).toFloat().coerceIn(0f, 1.5f)
                instGain = (call.argument<Double>("instrumentalGain") ?: 0.85).toFloat().coerceIn(0f, 1.5f)
                applyVolumes()
                result.success(null)
            }
            "setReverbPreset" -> result.success(null)
            else -> result.notImplemented()
        }
    }

    @SuppressLint("MissingPermission")
    private fun startRecording(outputPath: String, sampleRate: Int) {
        recordPath = outputPath
        recordSampleRate = sampleRate
        pcmBuffer = ByteArrayOutputStream()
        val minBuf = AudioRecord.getMinBufferSize(
            sampleRate,
            AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT
        ).coerceAtLeast(4096)

        val audioSource = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
            MediaRecorder.AudioSource.UNPROCESSED
        } else {
            MediaRecorder.AudioSource.MIC
        }

        val recorder = AudioRecord(
            audioSource,
            sampleRate,
            AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT,
            minBuf * 2
        )
        audioRecord = recorder
        recording = true
        recorder.startRecording()

        thread(name = "VoiceCoverRecorder") {
            val buf = ShortArray(2048)
            val byteBuf = ByteArray(buf.size * 2)
            while (recording) {
                val read = recorder.read(buf, 0, buf.size)
                if (read > 0) {
                    var sumSq = 0.0
                    var clipped = false
                    for (i in 0 until read) {
                        val s = buf[i]
                        val norm = s / 32768.0
                        sumSq += norm * norm
                        if (abs(norm) >= 0.985) clipped = true
                        byteBuf[i * 2] = (s.toInt() and 0xFF).toByte()
                        byteBuf[i * 2 + 1] = ((s.toInt() shr 8) and 0xFF).toByte()
                    }
                    pcmBuffer.write(byteBuf, 0, read * 2)
                    val rms = sqrt(sumSq / read).coerceAtLeast(1e-6)
                    val rmsDb = 20.0 * log10(rms)
                    mainHandler.post {
                        meterSink?.success(mapOf("rmsDb" to rmsDb, "clipping" to clipped))
                    }
                }
            }
        }
    }

    private fun stopRecording(): String {
        recording = false
        audioRecord?.run {
            try { stop() } catch (_: Exception) {}
            release()
        }
        audioRecord = null
        val pcmBytes = pcmBuffer.toByteArray()
        writeWavFile(File(recordPath), pcmBytes, recordSampleRate)
        return recordPath
    }

    private fun writeWavFile(file: File, pcmData: ByteArray, sampleRate: Int) {
        file.parentFile?.mkdirs()
        val totalDataLen = pcmData.size + 36
        val byteRate = sampleRate * 2
        val header = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN).apply {
            put("RIFF".toByteArray())
            putInt(totalDataLen)
            put("WAVE".toByteArray())
            put("fmt ".toByteArray())
            putInt(16)
            putShort(1)
            putShort(1)
            putInt(sampleRate)
            putInt(byteRate)
            putShort(2)
            putShort(16)
            put("data".toByteArray())
            putInt(pcmData.size)
        }.array()
        FileOutputStream(file).use {
            it.write(header)
            it.write(pcmData)
        }
    }

    private fun buildPlayer(url: String): MediaPlayer {
        return MediaPlayer().apply {
            setAudioAttributes(
                AudioAttributes.Builder()
                    .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC)
                    .setUsage(AudioAttributes.USAGE_MEDIA)
                    .build()
            )
            setDataSource(url)
            prepare()
        }
    }

    private fun loadDualTracks(aiUrl: String, origUrl: String, instUrl: String) {
        releasePlayers()
        aiPlayer = buildPlayer(aiUrl)
        origPlayer = buildPlayer(origUrl)
        instPlayer = buildPlayer(instUrl)
        applyVolumes()
    }

    private fun applyVolumes() {
        val vAi = if (useAiVocal) vocalGain.coerceAtMost(1f) else 0f
        val vOrig = if (!useAiVocal) vocalGain.coerceAtMost(1f) else 0f
        val vInst = instGain.coerceAtMost(1f)
        aiPlayer?.setVolume(vAi, vAi)
        origPlayer?.setVolume(vOrig, vOrig)
        instPlayer?.setVolume(vInst, vInst)
    }

    private fun releasePlayers() {
        listOf(aiPlayer, origPlayer, instPlayer).forEach {
            try { it?.stop() } catch (_: Exception) {}
            it?.release()
        }
        aiPlayer = null
        origPlayer = null
        instPlayer = null
    }
}
