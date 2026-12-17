/**
 * 進站彈窗廣告設定檔
 * 日後取得聯盟網（Affiliates.One）或蝦皮分潤素材後，
 * 只需把 imageUrl（廣告圖片網址）與 targetUrl（專屬分潤連結）填入並推上 GitHub 即可。
 */
window.PIZZAHOT_AD_CONFIG = {
  enabled: true, // true = 進站彈窗開啟；false = 暫時關閉
  displayMode: 'every-load', // 'every-load' = 每次重開、F5 或返回頁面跳一次；'cooldown' = 依 cooldownHours 冷卻；'once' = 關掉後不再自動跳
  cooldownHours: 24, // 僅在 displayMode 為 'cooldown' 時生效
  imageUrl: '', // 填入廣告圖片網址後，會自動從文字佔位切換為圖片廣告
  targetUrl: '', // 填入你的專屬分潤／推廣連結
  altText: '推薦優惠活動',
  placeholderText: '創作者認為這裡應該放一個廣告，但她還沒找到廣告：（'
};
