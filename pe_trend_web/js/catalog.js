/* ==========================================================================
   catalog.js — 內建台美股預設股群、對照字典與 2026/11 基準快照資料
   ========================================================================== */
(function (root) {
  'use strict';
  const VT = (root.ValTerm = root.ValTerm || {});

  const BUILTIN_STOCK_CATALOG = [
    { id: '2330', name: '台積電', sub: '晶圓代工', group: 'semi10' },
    { id: '2382', name: '廣達', sub: '代工/網通', group: 'semi10' },
    { id: '2317', name: '鴻海', sub: '代工/網通', group: 'semi10' },
    { id: '2345', name: '智邦', sub: '代工/網通', group: 'semi10' },
    { id: '2303', name: '聯電', sub: '晶圓代工', group: 'semi10' },
    { id: '5347', name: '世界先進', sub: '晶圓代工', group: 'semi10' },
    { id: '3036', name: '文曄', sub: '通路商', group: 'semi10' },
    { id: '3702', name: '大聯大', sub: '通路商', group: 'semi10' },
    { id: '6213', name: '聯茂', sub: '材料/化合物', group: 'semi10' },
    { id: '3105', name: '穩懋', sub: '材料/化合物', group: 'semi10' },

    { id: '2454', name: '聯發科', sub: 'SoC/網通/消費性', group: 'ic30' },
    { id: '2379', name: '瑞昱', sub: 'SoC/網通/消費性', group: 'ic30' },
    { id: '2458', name: '義隆', sub: 'SoC/網通/消費性', group: 'ic30' },
    { id: '3227', name: '原相', sub: 'SoC/網通/消費性', group: 'ic30' },
    { id: '4968', name: '立積', sub: 'SoC/網通/消費性', group: 'ic30' },
    { id: '6526', name: '達發', sub: 'SoC/網通/消費性', group: 'ic30' },
    { id: '2401', name: '凌陽', sub: 'SoC/網通/消費性', group: 'ic30' },
    { id: '3041', name: '揚智', sub: 'SoC/網通/消費性', group: 'ic30' },
    { id: '3661', name: '世芯-KY', sub: 'ASIC/IP/BMC', group: 'ic30' },
    { id: '3443', name: '創意', sub: 'ASIC/IP/BMC', group: 'ic30' },
    { id: '3035', name: '智原', sub: 'ASIC/IP/BMC', group: 'ic30' },
    { id: '3529', name: '力旺', sub: 'ASIC/IP/BMC', group: 'ic30' },
    { id: '5274', name: '信驊', sub: 'ASIC/IP/BMC', group: 'ic30' },
    { id: '6533', name: '晶心科', sub: 'ASIC/IP/BMC', group: 'ic30' },
    { id: '6643', name: 'M31', sub: 'ASIC/IP/BMC', group: 'ic30' },
    { id: '6531', name: '愛普*', sub: 'ASIC/IP/BMC', group: 'ic30' },
    { id: '3034', name: '聯詠', sub: '顯示驅動 DDIC', group: 'ic30' },
    { id: '3592', name: '瑞鼎', sub: '顯示驅動 DDIC', group: 'ic30' },
    { id: '8016', name: '矽創', sub: '顯示驅動 DDIC', group: 'ic30' },
    { id: '4961', name: '天鈺', sub: '顯示驅動 DDIC', group: 'ic30' },
    { id: '3545', name: '敦泰', sub: '顯示驅動 DDIC', group: 'ic30' },
    { id: '5269', name: '祥碩', sub: '高速傳輸', group: 'ic30' },
    { id: '4966', name: '譜瑞-KY', sub: '高速傳輸', group: 'ic30' },
    { id: '6104', name: '創惟', sub: '高速傳輸', group: 'ic30' },
    { id: '6756', name: '威鋒電子', sub: '高速傳輸', group: 'ic30' },
    { id: '6415', name: '矽力*-KY', sub: 'PMIC/MCU/記憶體控制', group: 'ic30' },
    { id: '8081', name: '致新', sub: 'PMIC/MCU/記憶體控制', group: 'ic30' },
    { id: '6138', name: '茂達', sub: 'PMIC/MCU/記憶體控制', group: 'ic30' },
    { id: '4919', name: '新唐', sub: 'PMIC/MCU/記憶體控制', group: 'ic30' },
    { id: '8299', name: '群聯', sub: 'PMIC/MCU/記憶體控制', group: 'ic30' },

    { id: 'NVDA', name: '輝達 NVIDIA', sub: '美股 AI晶片/GPU', group: 'us10' },
    { id: 'AAPL', name: '蘋果 Apple', sub: '美股 消費電子', group: 'us10' },
    { id: 'MSFT', name: '微軟 Microsoft', sub: '美股 雲端軟體', group: 'us10' },
    { id: 'AVGO', name: '博通 Broadcom', sub: '美股 網通/ASIC', group: 'us10' },
    { id: 'AMD',  name: '超微 AMD', sub: '美股 CPU/GPU', group: 'us10' },
    { id: 'QCOM', name: '高通 Qualcomm', sub: '美股 手機SoC', group: 'us10' },
    { id: 'TXN',  name: '德州儀器 TI', sub: '美股 類比IC', group: 'us10' },
    { id: 'INTC', name: '英特爾 Intel', sub: '美股 IDM/晶圓', group: 'us10' },
    { id: 'MU',   name: '美光 Micron', sub: '美股 記憶體', group: 'us10' },
    { id: 'GOOGL', name: 'Alphabet', sub: '美股 雲端/廣告', group: 'us10' },
  ];

  const BUILTIN_DICT = new Map(BUILTIN_STOCK_CATALOG.map(s => [s.id, { name: s.name, sub: s.sub }]));
  [
    ['2308', '台達電', '電子零組件'], ['2408', '南亞科', '記憶體'], ['3008', '大立光', '光電'],
    ['2357', '華碩', '電腦周邊'], ['3231', '緯創', 'AI伺服器'], ['6669', '緯穎', 'AI伺服器'],
    ['2376', '技嘉', 'AI伺服器'], ['2301', '光寶科', '電子零組件'], ['3711', '日月光投控', '封測'],
    ['2412', '中華電', '通信網路'], ['2881', '富邦金', '金融保險'], ['2882', '國泰金', '金融保險'],
    ['2891', '中信金', '金融保險'], ['2886', '兆豐金', '金融保險'], ['2308', '台達電', '電子零組件'],
    ['TSM', '台積電 ADR', '美股 晶圓代工'], ['TSLA', '特斯拉 Tesla', '美股 電動車/AI'],
    ['META', 'Meta Platforms', '美股 社群/AI'], ['AMZN', '亞馬遜 Amazon', '美股 雲端/電商'],
    ['ASML', '艾司摩爾 ASML', '美股 半導體設備'], ['ARM', '安謀 Arm', '美股 矽智財IP'],
    ['AMAT', '應用材料 AMAT', '美股 半導體設備'], ['LRCX', '科林研發 Lam', '美股 半導體設備'],
    ['KLAC', '科磊 KLA', '美股 半導體設備'], ['ORCL', '甲骨文 Oracle', '美股 企業軟體'],
    ['CRM', 'Salesforce', '美股 企業軟體'], ['ADBE', 'Adobe', '美股 創意軟體'],
    ['NFLX', '網飛 Netflix', '美股 串流影音'], ['COST', '好市多 Costco', '美股 零售消費'],
    ['LLY', '禮來 Eli Lilly', '美股 生技製藥'],
  ].forEach(([id, name, sub]) => {
    if (!BUILTIN_DICT.has(id)) BUILTIN_DICT.set(id, { name, sub });
  });

  const SNAPSHOT_DATA = {
    '2330': { close: 1420.0, pe: 21.83, meanPe: 22.15, lowPe: 15.93, highPe: 27.58, pbr: 7.45, medPbr: 4.80, yield: 1.48, startDate: '2007-01-02' },
    '2382': { close: 268.0,  pe: 10.81, meanPe: 15.45, lowPe: 10.64, highPe: 21.84, pbr: 4.25, medPbr: 2.35, yield: 4.85, startDate: '2007-01-02' },
    '2317': { close: 215.0,  pe: 13.22, meanPe: 14.76, lowPe: 10.58, highPe: 19.64, pbr: 1.82, medPbr: 1.25, yield: 3.10, startDate: '2007-01-02' },
    '2345': { close: 710.0,  pe: 22.18, meanPe: 32.81, lowPe: 20.20, highPe: 47.76, pbr: 8.90, medPbr: 6.40, yield: 2.35, startDate: '2007-01-02' },
    '2303': { close: 48.5,   pe: 12.85, meanPe: 18.48, lowPe: 12.08, highPe: 27.72, pbr: 1.62, medPbr: 1.28, yield: 5.90, startDate: '2007-01-02' },
    '5347': { close: 96.5,   pe: 21.75, meanPe: 24.80, lowPe: 5.94,  highPe: 47.25, pbr: 3.25, medPbr: 2.90, yield: 4.66, startDate: '2007-01-02' },
    '3036': { close: 112.0,  pe: 7.13,  meanPe: 11.55, lowPe: 8.21,  highPe: 16.06, pbr: 1.38, medPbr: 1.22, yield: 5.40, startDate: '2007-01-02' },
    '3702': { close: 69.8,   pe: 4.88,  meanPe: 11.74, lowPe: 8.96,  highPe: 14.85, pbr: 1.26, medPbr: 1.20, yield: 6.20, startDate: '2007-01-02' },
    '6213': { close: 98.2,   pe: 29.76, meanPe: 18.46, lowPe: 10.97, highPe: 29.97, pbr: 3.15, medPbr: 2.20, yield: 2.15, startDate: '2007-01-02' },
    '3105': { close: 132.0,  pe: 40.23, meanPe: 36.82, lowPe: 22.05, highPe: 54.92, pbr: 1.65, medPbr: 2.85, yield: 1.20, startDate: '2011-12-13' },

    '2454': { close: 1485.0, pe: 59.04, meanPe: 20.55, lowPe: 13.51, highPe: 28.85, pbr: 5.85, medPbr: 3.10, yield: 3.65, startDate: '2007-01-02' },
    '2379': { close: 545.0,  pe: 25.09, meanPe: 19.39, lowPe: 13.42, highPe: 26.15, pbr: 6.10, medPbr: 3.95, yield: 4.10, startDate: '2007-01-02' },
    '2458': { close: 148.0,  pe: 15.80, meanPe: 17.20, lowPe: 11.40, highPe: 24.80, pbr: 4.35, medPbr: 3.60, yield: 5.20, startDate: '2007-01-02' },
    '3227': { close: 225.0,  pe: 18.90, meanPe: 21.40, lowPe: 13.80, highPe: 32.50, pbr: 3.40, medPbr: 2.75, yield: 3.80, startDate: '2007-01-02' },
    '4968': { close: 118.0,  pe: 34.50, meanPe: 29.80, lowPe: 16.50, highPe: 52.00, pbr: 2.95, medPbr: 3.40, yield: 1.50, startDate: '2015-11-13' },
    '6526': { close: 520.0,  pe: 26.40, meanPe: 28.50, lowPe: 19.20, highPe: 41.00, pbr: 5.90, medPbr: 6.10, yield: 2.85, startDate: '2023-10-19' },
    '2401': { close: 29.8,   pe: 24.20, meanPe: 26.50, lowPe: 14.00, highPe: 45.00, pbr: 1.75, medPbr: 1.65, yield: 2.40, startDate: '2007-01-02' },
    '3041': { close: 24.5,   pe: 31.00, meanPe: 28.00, lowPe: 15.00, highPe: 48.00, pbr: 1.45, medPbr: 1.35, yield: 0.00, startDate: '2007-01-02' },

    '3661': { close: 2850.0, pe: 38.34, meanPe: 74.98, lowPe: 43.92, highPe: 117.70, pbr: 7.20, medPbr: 8.50, yield: 1.15, startDate: '2014-10-28' },
    '3443': { close: 1620.0, pe: 102.80, meanPe: 66.64, lowPe: 36.49, highPe: 109.10, pbr: 18.50, medPbr: 12.20, yield: 0.95, startDate: '2007-01-02' },
    '3035': { close: 242.0,  pe: 54.95, meanPe: 30.75, lowPe: 18.92, highPe: 45.75, pbr: 5.80, medPbr: 3.45, yield: 1.65, startDate: '2007-01-02' },
    '3529': { close: 2480.0, pe: 58.57, meanPe: 87.20, lowPe: 47.00, highPe: 151.00, pbr: 48.00, medPbr: 42.00, yield: 1.10, startDate: '2011-01-24' },
    '5274': { close: 4120.0, pe: 60.43, meanPe: 84.16, lowPe: 48.31, highPe: 126.30, pbr: 24.50, medPbr: 22.00, yield: 1.35, startDate: '2013-04-30' },
    '6533': { close: 385.0,  pe: 68.50, meanPe: 78.00, lowPe: 45.00, highPe: 125.00, pbr: 4.10, medPbr: 5.40, yield: 0.40, startDate: '2017-03-14' },
    '6643': { close: 690.0,  pe: 52.30, meanPe: 64.50, lowPe: 38.00, highPe: 98.00, pbr: 11.20, medPbr: 10.50, yield: 1.25, startDate: '2019-01-23' },
    '6531': { close: 345.0,  pe: 36.80, meanPe: 44.20, lowPe: 25.00, highPe: 72.00, pbr: 4.60, medPbr: 4.90, yield: 2.10, startDate: '2016-05-31' },

    '3034': { close: 512.0,  pe: 13.57, meanPe: 13.69, lowPe: 9.95,  highPe: 18.19, pbr: 4.45, medPbr: 3.90, yield: 6.15, startDate: '2007-01-02' },
    '3592': { close: 398.0,  pe: 14.20, meanPe: 15.60, lowPe: 10.20, highPe: 22.50, pbr: 3.15, medPbr: 3.20, yield: 5.60, startDate: '2022-01-07' },
    '8016': { close: 246.0,  pe: 13.90, meanPe: 14.50, lowPe: 9.80,  highPe: 20.10, pbr: 2.85, medPbr: 2.65, yield: 5.80, startDate: '2007-01-02' },
    '4961': { close: 228.0,  pe: 15.10, meanPe: 16.80, lowPe: 10.50, highPe: 25.40, pbr: 1.75, medPbr: 1.90, yield: 4.90, startDate: '2018-10-17' },
    '3545': { close: 86.5,   pe: 22.40, meanPe: 20.80, lowPe: 11.20, highPe: 34.00, pbr: 1.85, medPbr: 1.75, yield: 2.80, startDate: '2013-11-08' },

    '5269': { close: 1560.0, pe: 11.33, meanPe: 37.01, lowPe: 22.69, highPe: 53.31, pbr: 5.20, medPbr: 7.80, yield: 2.60, startDate: '2012-12-12' },
    '4966': { close: 745.0,  pe: 11.84, meanPe: 20.66, lowPe: 13.39, highPe: 29.81, pbr: 2.95, medPbr: 4.20, yield: 3.45, startDate: '2011-09-13' },
    '6104': { close: 142.0,  pe: 24.50, meanPe: 26.80, lowPe: 14.20, highPe: 42.00, pbr: 4.10, medPbr: 3.60, yield: 2.30, startDate: '2007-01-02' },
    '6756': { close: 168.0,  pe: 27.60, meanPe: 31.20, lowPe: 18.00, highPe: 49.50, pbr: 3.65, medPbr: 4.10, yield: 2.50, startDate: '2020-12-24' },

    '6415': { close: 395.0,  pe: 28.88, meanPe: 54.11, lowPe: 29.02, highPe: 92.42, pbr: 4.15, medPbr: 6.80, yield: 1.30, startDate: '2013-12-12' },
    '8081': { close: 226.0,  pe: 13.80, meanPe: 15.20, lowPe: 10.60, highPe: 21.80, pbr: 3.10, medPbr: 2.75, yield: 5.95, startDate: '2007-01-02' },
    '6138': { close: 188.0,  pe: 16.20, meanPe: 17.50, lowPe: 11.80, highPe: 24.60, pbr: 3.45, medPbr: 2.95, yield: 4.80, startDate: '2007-01-02' },
    '4919': { close: 94.5,   pe: 26.80, meanPe: 22.40, lowPe: 13.50, highPe: 36.00, pbr: 2.15, medPbr: 2.30, yield: 2.90, startDate: '2010-09-27' },
    '8299': { close: 528.0,  pe: 4.56,  meanPe: 13.40, lowPe: 8.50,  highPe: 21.20, pbr: 2.35, medPbr: 2.10, yield: 4.35, startDate: '2007-01-02' },

    'NVDA':  { close: 142.50, pe: 48.20, meanPe: 44.50, lowPe: 21.00, highPe: 85.00, pbr: 46.50, medPbr: 22.00, yield: 0.03, startDate: '2009-01-02' },
    'AAPL':  { close: 234.00, pe: 34.80, meanPe: 24.50, lowPe: 11.20, highPe: 38.50, pbr: 52.00, medPbr: 18.50, yield: 0.43, startDate: '2009-01-02' },
    'MSFT':  { close: 432.00, pe: 35.40, meanPe: 27.80, lowPe: 12.50, highPe: 39.20, pbr: 11.80, medPbr: 8.90,  yield: 0.76, startDate: '2009-01-02' },
    'AVGO':  { close: 178.00, pe: 36.50, meanPe: 26.40, lowPe: 11.80, highPe: 45.00, pbr: 12.40, medPbr: 6.50,  yield: 1.24, startDate: '2009-08-06' },
    'AMD':   { close: 146.00, pe: 42.10, meanPe: 46.00, lowPe: 18.00, highPe: 95.00, pbr: 4.15,  medPbr: 4.80,  yield: 0.00, startDate: '2009-01-02' },
    'QCOM':  { close: 165.00, pe: 18.40, meanPe: 19.20, lowPe: 11.50, highPe: 31.00, pbr: 7.20,  medPbr: 5.80,  yield: 2.06, startDate: '2009-01-02' },
    'TXN':   { close: 204.00, pe: 34.20, meanPe: 22.80, lowPe: 12.40, highPe: 35.50, pbr: 10.60, medPbr: 7.40,  yield: 2.66, startDate: '2009-01-02' },
    'INTC':  { close: 23.80,  pe: 28.50, meanPe: 14.60, lowPe: 8.20,  highPe: 32.00, pbr: 1.02,  medPbr: 2.15,  yield: 0.00, startDate: '2009-01-02' },
    'MU':    { close: 104.50, pe: 16.80, meanPe: 15.40, lowPe: 5.50,  highPe: 34.00, pbr: 2.55,  medPbr: 1.85,  yield: 0.44, startDate: '2009-01-02' },
    'GOOGL': { close: 176.00, pe: 23.20, meanPe: 25.60, lowPe: 14.80, highPe: 36.40, pbr: 7.10,  medPbr: 5.40,  yield: 0.45, startDate: '2009-01-02' },
  };

  function isUSStock(id) {
    return /^[A-Za-z]{1,6}([.-][A-Za-z]{1,2})?$/.test(String(id || '').trim());
  }

  function getMarket(id) {
    return isUSStock(id) ? 'US' : 'TW';
  }

  function getCurrencyUnit(id) {
    return isUSStock(id) ? 'USD' : '元';
  }

  function lookupStockMeta(id) {
    const key = String(id || '').trim().toUpperCase();
    return BUILTIN_DICT.get(key) || null;
  }

  function normalizeStockItem(item) {
    const id = String(item?.id || '').trim().toUpperCase();
    const meta = lookupStockMeta(id);
    const isUs = isUSStock(id);
    const rawName = String(item?.name || '').trim();
    const rawSub = String(item?.sub || '').trim();
    return {
      id,
      name: rawName || meta?.name || (isUs ? id : `台股 ${id}`),
      sub: rawSub || meta?.sub || (isUs ? '美股自訂' : '自訂匯入'),
      note: String(item?.note || '').trim(),
      needsInfo: item?.needsInfo !== undefined ? Boolean(item.needsInfo) : (!rawName && !meta),
    };
  }

  function buildBuiltinGroups() {
    const toItem = s => ({ id: s.id, name: s.name, sub: s.sub, note: '' });
    const semi10 = BUILTIN_STOCK_CATALOG.filter(s => s.group === 'semi10').map(toItem);
    const ic30 = BUILTIN_STOCK_CATALOG.filter(s => s.group === 'ic30').map(toItem);
    const us10 = BUILTIN_STOCK_CATALOG.filter(s => s.group === 'us10').map(toItem);
    return [
      {
        id: 'tw_semi10',
        name: '台股權值半導體',
        icon: '🇹🇼',
        builtin: true,
        description: '台股晶圓代工、代工網通、通路與材料龍頭 (10檔)',
        stocks: semi10,
      },
      {
        id: 'tw_ic30',
        name: '台股 IC 設計',
        icon: '🇹🇼',
        builtin: true,
        description: 'SoC、ASIC/IP、DDIC、高速傳輸與 PMIC (30檔)',
        stocks: ic30,
      },
      {
        id: 'tw_all40',
        name: '台股 40 檔合併',
        icon: '📊',
        builtin: true,
        description: '台股權值 10 檔 + IC 設計 30 檔完整清單',
        stocks: [...semi10.map(x => ({ ...x })), ...ic30.map(x => ({ ...x }))],
      },
      {
        id: 'us_tech10',
        name: '美股科技龍頭',
        icon: '🇺🇸',
        builtin: true,
        description: '美股半導體、雲端與消費電子龍頭 (10檔)',
        stocks: us10,
      },
    ];
  }

  function createDefaultWatchlists(legacyCustom = []) {
    const groups = buildBuiltinGroups();
    groups.push({
      id: 'custom_default',
      name: '我的自選名單',
      icon: '⭐',
      builtin: false,
      description: '可自由混放台美股的自訂觀察清單',
      stocks: Array.isArray(legacyCustom) ? legacyCustom.filter(x => x && x.id).map(normalizeStockItem) : [],
    });
    return {
      version: 1,
      activeGroupId: 'tw_all40',
      selectedGroupIds: ['tw_all40'],
      updatedAt: new Date().toISOString(),
      groups,
    };
  }

  VT.BUILTIN_STOCK_CATALOG = BUILTIN_STOCK_CATALOG;
  VT.BUILTIN_DICT = BUILTIN_DICT;
  VT.SNAPSHOT_DATA = SNAPSHOT_DATA;
  VT.isUSStock = isUSStock;
  VT.getMarket = getMarket;
  VT.getCurrencyUnit = getCurrencyUnit;
  VT.lookupStockMeta = lookupStockMeta;
  VT.normalizeStockItem = normalizeStockItem;
  VT.buildBuiltinGroups = buildBuiltinGroups;
  VT.createDefaultWatchlists = createDefaultWatchlists;
})(window);
