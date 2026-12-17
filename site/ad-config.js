/**
 * 進站彈窗廣告設定檔
 * 日後取得聯盟網（Affiliates.One）或蝦皮分潤素材後，
 * 只需把 imageUrl（廣告圖片網址）與 targetUrl（專屬分潤連結）填入並推上 GitHub 即可。
 */
window.PIZZAHOT_AD_CONFIG = {
  enabled: true, // true = 進站彈窗開啟；false = 暫時關閉
  cooldownHours: 0, // 0 = 關掉後不再跳出；可改 24 代表每 24 小時最多跳一次
  imageUrl: '', // 填入廣告圖片網址後，會自動從文字佔位切換為圖片廣告
  targetUrl: '', // 填入你的專屬分潤／推廣連結
  altText: '推薦優惠活動',
  placeholderText: '創作者認為這裡應該放一個廣告，但她還沒找到廣告：（'
};
