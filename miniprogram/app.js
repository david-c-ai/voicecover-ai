const api = require('./utils/api');

App({
  globalData: {
    selectedVoice: null,
    activeJobId: null,
    serverConnected: false,
  },

  onLaunch() {
    if (wx.setInnerAudioOption) {
      wx.setInnerAudioOption({
        mixWithOther: false,
        obeyMuteSwitch: false,
      });
    }
    this.checkServerHealth();
  },

  async checkServerHealth() {
    const ok = await api.checkHealth();
    this.globalData.serverConnected = ok;
    return ok;
  },
});
