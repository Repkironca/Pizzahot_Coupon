/**
 * 進站彈窗廣告設定檔
 * 在 ads 陣列中新增／移除廣告項目即可自動隨機輪播（每次彈出不連續重複同一則）。
 */
window.PIZZAHOT_AD_CONFIG = {
  enabled: true, // true = 進站彈窗開啟；false = 暫時關閉
  displayMode: 'every-load', // 'every-load' = 每次重開、F5 或返回頁面跳一次；'cooldown' = 依 cooldownHours 冷卻；'once' = 關掉後不再自動跳
  cooldownHours: 24, // 僅在 displayMode 為 'cooldown' 時生效
  imageUrl: '', // 舊版單圖相容欄位（ads 有值時優先使用 ads）
  targetUrl: '',
  altText: '推薦優惠活動',
  noteLines: [
    '順手點進去連結就能幫助到網站開發者！嗯嗯嗯',
    '就算你沒有買廣告產品、就算你沒有立刻下單也沒關係'
  ],
  ads: [
    {
      imageUrl: './ads/ad-1-drink.jpg',
      targetUrl: 'https://s.shopee.tw/3g6VvFfsrD',
      altText: '生活泡沫 300ml×24入',
      priceText: '$146 / 24 入'
    },
    {
      imageUrl: './ads/ad-2-socks.jpg',
      targetUrl: 'https://s.shopee.tw/60UQhf7q8U',
      altText: '日系馬卡龍隱形襪',
      priceText: '$7 / 雙（還有額外折扣）'
    },
    {
      imageUrl: './ads/ad-3-tissue.jpg',
      targetUrl: 'https://s.shopee.tw/8KsLTzxTCP',
      altText: '蝦小編抽取式衛生紙 150抽×12包',
      priceText: '$107 / 12 包'
    },
    {
      imageUrl: './ads/ad-4-powerbank.jpg',
      targetUrl: 'https://s.shopee.tw/6AnquBjoUk',
      altText: 'APEXGEAR 20000mAh 隨身行動電源',
      priceText: '$299 / 個'
    },
    {
      imageUrl: './ads/ad-5-ipass.jpg',
      targetUrl: 'https://s.shopee.tw/5fraJM5Yfr',
      altText: '迪士尼狸想世界 蜥蜴 TOM 一卡通',
      priceText: '$209 / 個'
    }
  ],
  placeholderText: '創作者認為這裡應該放一個廣告，但她還沒找到廣告：（'
};
