const api = require('../../utils/api');

Page({
  data: {
    selectedVoice: null,
    songs: [],
    importing: false,
    submitting: false,
  },

  onShow() {
    const app = getApp();
    this.setData({ selectedVoice: app.globalData.selectedVoice || null });
    this.loadSongs();
  },

  async onPullDownRefresh() {
    await this.loadSongs();
    wx.stopPullDownRefresh();
  },

  goClone() {
    wx.switchTab({ url: '/pages/clone/clone' });
  },

  async loadSongs() {
    try {
      const voice = getApp().globalData.selectedVoice;
      const list = await api.listSongs(voice ? voice.id : '');
      const decorated = list.map((s) => {
        const shift = s.recommended_pitch_shift || 0;
        const shiftLabel = shift === 0 ? '原调契合' : `建议 ${shift > 0 ? '+' + shift : shift} 半音`;
        return Object.assign({}, s, { shiftLabel });
      });
      this.setData({
        selectedVoice: voice || null,
        songs: decorated,
      });
    } catch (err) {
      wx.showToast({ title: err.message || '加载曲库失败', icon: 'none' });
    }
  },

  onImportWechatAudio() {
    wx.chooseMessageFile({
      count: 1,
      type: 'file',
      extension: ['mp3', 'wav', 'm4a', 'aac', 'flac'],
      success: async (res) => {
        const file = res.tempFiles && res.tempFiles[0];
        if (!file) return;
        this.setData({ importing: true });
        wx.showLoading({ title: '正在人声分离...' });
        try {
          const title = (file.name || '微信导入歌曲').replace(/\.[^.]+$/, '');
          await api.importSong(file.path, title);
          await this.loadSongs();
          wx.hideLoading();
          wx.showToast({ title: '导入并分离完成', icon: 'success' });
        } catch (err) {
          wx.hideLoading();
          wx.showToast({ title: err.message || '音频导入失败', icon: 'none' });
        } finally {
          this.setData({ importing: false });
        }
      },
    });
  },

  async onStartCover(e) {
    const voice = getApp().globalData.selectedVoice;
    if (!voice) {
      wx.showToast({ title: '请先录制个人声纹', icon: 'none' });
      return;
    }
    const songId = e.currentTarget.dataset.id;
    const scope = e.currentTarget.dataset.scope || 'chorus_preview';
    this.setData({ submitting: true });
    wx.showLoading({ title: '提交合成任务...' });
    try {
      const job = await api.createCoverJob({
        voice_profile_id: voice.id,
        song_track_id: songId,
        job_scope: scope,
        reverb_preset: 'studio',
      });
      getApp().globalData.activeJobId = job.id;
      wx.hideLoading();
      wx.switchTab({ url: '/pages/player/player' });
    } catch (err) {
      wx.hideLoading();
      wx.showToast({ title: err.message || '创建任务失败', icon: 'none' });
    } finally {
      this.setData({ submitting: false });
    }
  },
});
