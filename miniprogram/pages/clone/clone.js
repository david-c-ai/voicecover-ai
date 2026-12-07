const api = require('../../utils/api');

Page({
  data: {
    apiBaseUrl: api.getBaseUrl(),
    serverConnected: false,
    showServerModal: false,
    serverInput: api.getBaseUrl(),
    challenge: null,
    voiceName: '我的专属声线',
    mode: 'zero_shot',
    deleteRawAfter: false,
    isRecording: false,
    isUploading: false,
    recordSec: 0,
    recordedFilePath: '',
    voices: [],
    selectedVoiceId: '',
  },

  onLoad() {
    this._initRecorder();
    this.bootstrap();
  },

  onShow() {
    const app = getApp();
    if (app.globalData.selectedVoice) {
      this.setData({ selectedVoiceId: app.globalData.selectedVoice.id });
    }
    this.refreshVoices();
  },

  onUnload() {
    this._clearTimer();
  },

  async onPullDownRefresh() {
    await this.bootstrap();
    wx.stopPullDownRefresh();
  },

  _initRecorder() {
    const rm = wx.getRecorderManager();
    this._recorder = rm;

    rm.onStart(() => {
      this._clearTimer();
      this.setData({ isRecording: true, recordSec: 0, recordedFilePath: '' });
      this._timer = setInterval(() => {
        this.setData({ recordSec: this.data.recordSec + 1 });
      }, 1000);
    });

    rm.onStop((res) => {
      this._clearTimer();
      this.setData({
        isRecording: false,
        recordedFilePath: (res && res.tempFilePath) || '',
      });
      if (res && res.tempFilePath) {
        wx.showToast({ title: '录音完成，可生成声纹', icon: 'success' });
      }
    });

    rm.onError((err) => {
      this._clearTimer();
      this.setData({ isRecording: false });
      wx.showToast({ title: (err && err.errMsg) || '录音失败', icon: 'none' });
    });
  },

  _clearTimer() {
    if (this._timer) {
      clearInterval(this._timer);
      this._timer = null;
    }
  },

  async bootstrap() {
    const ok = await api.checkHealth();
    this.setData({
      apiBaseUrl: api.getBaseUrl(),
      serverInput: api.getBaseUrl(),
      serverConnected: ok,
    });
    if (!ok) return;
    await Promise.all([this.loadChallenge(), this.refreshVoices()]);
  },

  async loadChallenge() {
    try {
      const ch = await api.createLivenessChallenge();
      this.setData({ challenge: ch });
    } catch (e) {
      this.setData({ challenge: null });
    }
  },

  async refreshVoices() {
    try {
      const list = await api.listVoices();
      const app = getApp();
      let selected = app.globalData.selectedVoice;
      if (!selected && list.length > 0) {
        selected = list[0];
        app.globalData.selectedVoice = selected;
      } else if (selected && !list.some((v) => v.id === selected.id)) {
        selected = list[0] || null;
        app.globalData.selectedVoice = selected;
      }
      this.setData({
        voices: list,
        selectedVoiceId: selected ? selected.id : '',
      });
    } catch (e) {}
  },

  onNameInput(e) {
    this.setData({ voiceName: e.detail.value });
  },

  onSelectMode(e) {
    this.setData({ mode: e.currentTarget.dataset.mode });
  },

  onToggleDeleteRaw(e) {
    this.setData({ deleteRawAfter: Boolean(e.detail.value) });
  },

  onToggleRecord() {
    if (this.data.isRecording) {
      this._recorder.stop();
      return;
    }
    wx.authorize({
      scope: 'scope.record',
      success: () => {
        this._recorder.start({
          duration: 180000,
          sampleRate: 44100,
          numberOfChannels: 1,
          encodeBitRate: 192000,
          format: 'mp3',
        });
      },
      fail: () => {
        wx.showModal({
          title: '需要麦克风权限',
          content: '请开启小程序录音权限以采集你的专属声纹。',
          success: (res) => {
            if (res.confirm) wx.openSetting();
          },
        });
      },
    });
  },

  async onSubmitVoice() {
    if (!this.data.recordedFilePath) return;
    this.setData({ isUploading: true });
    wx.showLoading({ title: '声纹建模中...' });
    try {
      const formData = {
        name: (this.data.voiceName || '').trim() || '我的专属声线',
        mode: this.data.mode,
        delete_raw_after_modeling: String(this.data.deleteRawAfter),
      };
      if (this.data.challenge && this.data.challenge.challenge_id) {
        formData.challenge_id = this.data.challenge.challenge_id;
      }
      const res = await api.uploadVoice(this.data.recordedFilePath, formData);
      const app = getApp();
      app.globalData.selectedVoice = res.voice;
      await Promise.all([this.refreshVoices(), this.loadChallenge()]);
      wx.hideLoading();
      wx.showModal({
        title: '声纹建档成功',
        content: `已识别音域 ${res.voice.vocal_range}（${res.voice.voice_register_tag}），立即去曲库挑一首歌试听？`,
        confirmText: '去选歌',
        success: (r) => {
          if (r.confirm) {
            wx.switchTab({ url: '/pages/songs/songs' });
          }
        },
      });
    } catch (err) {
      wx.hideLoading();
      wx.showToast({ title: err.message || '声纹建模失败', icon: 'none', duration: 3000 });
    } finally {
      this.setData({ isUploading: false });
    }
  },

  onPickVoice(e) {
    const id = e.currentTarget.dataset.id;
    const found = this.data.voices.find((v) => v.id === id);
    if (!found) return;
    getApp().globalData.selectedVoice = found;
    this.setData({ selectedVoiceId: found.id });
    wx.showToast({ title: `已切换：${found.name}`, icon: 'none' });
  },

  onDeleteVoice(e) {
    const id = e.currentTarget.dataset.id;
    wx.showModal({
      title: '彻底删除声纹',
      content: '确认永久销毁该声纹特征及原始录音？此操作不可撤销。',
      confirmColor: '#f43f5e',
      success: async (res) => {
        if (!res.confirm) return;
        try {
          await api.deleteVoice(id);
          const app = getApp();
          if (app.globalData.selectedVoice && app.globalData.selectedVoice.id === id) {
            app.globalData.selectedVoice = null;
          }
          await this.refreshVoices();
          wx.showToast({ title: '已物理删除', icon: 'success' });
        } catch (err) {
          wx.showToast({ title: err.message || '删除失败', icon: 'none' });
        }
      },
    });
  },

  openServerModal() {
    this.setData({ showServerModal: true, serverInput: this.data.apiBaseUrl });
  },

  closeServerModal() {
    this.setData({ showServerModal: false });
  },

  onServerInput(e) {
    this.setData({ serverInput: e.detail.value });
  },

  async saveServerUrl() {
    const saved = api.setBaseUrl(this.data.serverInput);
    this.setData({ apiBaseUrl: saved, showServerModal: false });
    wx.showLoading({ title: '检测连通性...' });
    await this.bootstrap();
    wx.hideLoading();
    wx.showToast({
      title: this.data.serverConnected ? '服务器连接成功' : '无法连接，请检查地址与网络',
      icon: this.data.serverConnected ? 'success' : 'none',
    });
  },
});
