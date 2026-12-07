const api = require('../../utils/api');

Page({
  data: {
    job: null,
    isPlaying: false,
    useAiVocal: true,
    vocalVolumePct: 100,
    instVolumePct: 85,
    pitchShift: 0,
    reverbPreset: 'studio',
    watermarkText: '',
    reverbOptions: [
      { value: 'studio', label: '录音棚' },
      { value: 'ktv', label: 'KTV' },
      { value: 'livehouse', label: '现场' },
      { value: 'dry', label: '纯净干声' },
    ],
  },

  onShow() {
    const jobId = getApp().globalData.activeJobId;
    if (jobId && (!this.data.job || this.data.job.id !== jobId)) {
      this.watchJob(jobId);
    }
  },

  onHide() {
    this._stopPlayback();
  },

  onUnload() {
    this._cleanupWatchers();
    this._destroyAudios();
  },

  goSongs() {
    wx.switchTab({ url: '/pages/songs/songs' });
  },

  _cleanupWatchers() {
    if (this._pollTimer) {
      clearInterval(this._pollTimer);
      this._pollTimer = null;
    }
    if (this._socketTask) {
      try {
        this._socketTask.close();
      } catch (e) {}
      this._socketTask = null;
    }
  },

  _destroyAudios() {
    ['ai', 'orig', 'inst'].forEach((key) => {
      if (this._audios && this._audios[key]) {
        try {
          this._audios[key].stop();
          this._audios[key].destroy();
        } catch (e) {}
      }
    });
    this._audios = null;
    this.setData({ isPlaying: false });
  },

  async watchJob(jobId) {
    this._cleanupWatchers();
    this._destroyAudios();
    this.setData({ watermarkText: '' });

    await this._fetchJobSnapshot(jobId);
    if (this.data.job && (this.data.job.status === 'completed' || this.data.job.status === 'failed')) {
      return;
    }

    // Try WebSocket real-time updates + fallback polling for reliability
    try {
      const wsUrl = api.toWebSocketUrl(`/api/v1/jobs/${jobId}/stream`);
      const sock = wx.connectSocket({ url: wsUrl });
      this._socketTask = sock;
      sock.onMessage(async (msg) => {
        try {
          const ev = JSON.parse(msg.data);
          if (ev.status === 'completed' || ev.status === 'failed') {
            this._cleanupWatchers();
            await this._fetchJobSnapshot(jobId);
          } else if (this.data.job) {
            this.setData({
              'job.status': ev.status || this.data.job.status,
              'job.progress_pct': ev.progress_pct || this.data.job.progress_pct,
              'job.stage_message': ev.stage_message || this.data.job.stage_message,
            });
          }
        } catch (e) {}
      });
    } catch (e) {}

    this._pollTimer = setInterval(async () => {
      await this._fetchJobSnapshot(jobId);
      if (this.data.job && (this.data.job.status === 'completed' || this.data.job.status === 'failed')) {
        this._cleanupWatchers();
      }
    }, 1500);
  },

  async _fetchJobSnapshot(jobId) {
    try {
      const job = await api.getCoverJob(jobId);
      const alreadyLoaded = this._loadedJobId === job.id && this._audios;
      this.setData({
        job,
        pitchShift: job.pitch_shift_semitones,
        reverbPreset: job.reverb_preset || 'studio',
      });
      if (job.status === 'completed' && !alreadyLoaded) {
        this._prepareDualTracks(job);
      }
    } catch (err) {
      wx.showToast({ title: err.message || '获取任务进度失败', icon: 'none' });
    }
  },

  _prepareDualTracks(job) {
    this._destroyAudios();
    const ai = wx.createInnerAudioContext();
    const orig = wx.createInnerAudioContext();
    const inst = wx.createInnerAudioContext();

    ai.src = api.resolveMediaUrl(job.ai_vocal_url);
    orig.src = api.resolveMediaUrl(job.orig_vocal_url);
    inst.src = api.resolveMediaUrl(job.instrumental_url);

    ai.onEnded(() => this._stopPlayback());
    ai.onError((err) => {
      this._stopPlayback();
      wx.showToast({ title: (err && err.errMsg) || '音频播放失败', icon: 'none' });
    });

    this._audios = { ai, orig, inst };
    this._loadedJobId = job.id;
    this._applyVolumes();
  },

  _applyVolumes() {
    if (!this._audios) return;
    const vGain = Math.max(0, Math.min(1, this.data.vocalVolumePct / 100));
    const iGain = Math.max(0, Math.min(1, this.data.instVolumePct / 100));
    this._audios.ai.volume = this.data.useAiVocal ? vGain : 0;
    this._audios.orig.volume = this.data.useAiVocal ? 0 : vGain;
    this._audios.inst.volume = iGain;
  },

  _stopPlayback() {
    if (this._audios) {
      try {
        this._audios.ai.stop();
        this._audios.orig.stop();
        this._audios.inst.stop();
      } catch (e) {}
    }
    this.setData({ isPlaying: false });
  },

  onTogglePlay() {
    if (!this._audios) return;
    if (this.data.isPlaying) {
      this._stopPlayback();
      return;
    }
    this._applyVolumes();
    this._audios.ai.seek(0);
    this._audios.orig.seek(0);
    this._audios.inst.seek(0);
    this._audios.ai.play();
    this._audios.orig.play();
    this._audios.inst.play();
    this.setData({ isPlaying: true });
  },

  onSwitchVocal(e) {
    const useAi = e.currentTarget.dataset.ai === '1';
    this.setData({ useAiVocal: useAi });
    this._applyVolumes();
  },

  onVocalVolumeChange(e) {
    this.setData({ vocalVolumePct: Number(e.detail.value) });
    this._applyVolumes();
  },

  onInstVolumeChange(e) {
    this.setData({ instVolumePct: Number(e.detail.value) });
    this._applyVolumes();
  },

  onPitchChange(e) {
    this.setData({ pitchShift: Number(e.detail.value) });
  },

  onSelectReverb(e) {
    this.setData({ reverbPreset: e.currentTarget.dataset.val });
  },

  async onResynthesize() {
    const job = this.data.job;
    if (!job) return;
    this._stopPlayback();
    wx.showLoading({ title: '重新合成中...' });
    try {
      const next = await api.createCoverJob({
        voice_profile_id: job.voice_profile_id,
        song_track_id: job.song_track_id,
        job_scope: job.job_scope,
        pitch_shift_semitones: this.data.pitchShift,
        reverb_preset: this.data.reverbPreset,
      });
      getApp().globalData.activeJobId = next.id;
      wx.hideLoading();
      await this.watchJob(next.id);
    } catch (err) {
      wx.hideLoading();
      wx.showToast({ title: err.message || '重新合成失败', icon: 'none' });
    }
  },

  async onVerifyWatermark() {
    const job = this.data.job;
    if (!job) return;
    try {
      const res = await api.verifyWatermark(job.id);
      this.setData({
        watermarkText: `🛡️ ${res.notice}（置信度 Z=${res.z_score}）`,
      });
    } catch (err) {
      wx.showToast({ title: err.message || '水印核验失败', icon: 'none' });
    }
  },
});
