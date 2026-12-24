"""美股個股卡用的中文對照（docs/lab_uscard80_plan.md 第 8.2 節）：GICS 細產業、券商評等、內部人職稱、同產業公司的中文名。
查不到的照英文原文（zh() 回 None，由呼叫的地方決定怎麼寫）；同產業公司名只收台灣媒體常用的譯名，沒有通用譯名的不硬翻。"""
from __future__ import annotations

import re

GICS = {
    "Advertising": "廣告", "Aerospace & Defense": "航太與國防", "Agricultural & Farm Machinery": "農業機械", "Agricultural Products & Services": "農產品",
    "Air Freight & Logistics": "航空貨運與物流", "Alternative Carriers": "其他電信", "Aluminum": "鋁", "Apparel Retail": "服飾零售",
    "Apparel, Accessories & Luxury Goods": "服飾與精品", "Application Software": "應用軟體", "Asset Management & Custody Banks": "資產管理與保管銀行",
    "Automobile Manufacturers": "汽車製造", "Automotive Parts & Equipment": "汽車零組件", "Automotive Retail": "汽車零售", "Biotechnology": "生技",
    "Broadcasting": "廣播電視", "Broadline Retail": "綜合零售與電商", "Building Products": "建材產品", "Cable & Satellite": "有線與衛星電視",
    "Cargo Ground Transportation": "陸上貨運", "Casinos & Gaming": "賭場與博弈", "Coal & Consumable Fuels": "煤與燃料",
    "Commercial & Residential Mortgage Finance": "房貸金融", "Commercial Printing": "商業印刷", "Commodity Chemicals": "大宗化學品",
    "Communications Equipment": "通訊設備", "Computer & Electronics Retail": "3C 零售", "Construction & Engineering": "營建工程",
    "Construction Machinery & Heavy Transportation Equipment": "工程機械與重型車", "Construction Materials": "營建材料", "Consumer Electronics": "消費電子",
    "Consumer Finance": "消費金融", "Consumer Staples Merchandise Retail": "量販與民生零售", "Copper": "銅礦", "Data Center REITs": "資料中心不動產信託",
    "Data Processing & Outsourced Services": "資料處理與外包", "Distillers & Vintners": "酒類", "Distributors": "經銷", "Diversified Banks": "大型綜合銀行",
    "Diversified Capital Markets": "綜合資本市場", "Diversified Chemicals": "綜合化學", "Diversified Financial Services": "綜合金融服務",
    "Diversified Metals & Mining": "綜合金屬與採礦", "Diversified REITs": "綜合不動產信託", "Diversified Support Services": "綜合支援服務",
    "Education Services": "教育服務", "Electric Utilities": "電力公用事業", "Electrical Components & Equipment": "電力設備與零組件", "Electronic Components": "電子零組件",
    "Electronic Equipment & Instruments": "電子設備與儀器", "Electronic Manufacturing Services": "電子代工", "Environmental & Facilities Services": "環保與設施服務",
    "Fertilizers & Agricultural Chemicals": "肥料與農業化學", "Financial Exchanges & Data": "交易所與金融資訊", "Food Distributors": "食品經銷", "Food Retail": "食品零售",
    "Footwear": "鞋類", "Gas Utilities": "天然氣公用事業", "Gold": "金礦", "Health Care Distributors": "醫藥經銷", "Health Care Equipment": "醫療設備",
    "Health Care Facilities": "醫療院所", "Health Care REITs": "醫療不動產信託", "Health Care Services": "醫療服務", "Health Care Supplies": "醫療耗材",
    "Health Care Technology": "醫療資訊", "Heavy Electrical Equipment": "重電設備", "Home Furnishings": "家具家飾", "Home Improvement Retail": "居家修繕零售",
    "Homebuilding": "住宅建商", "Homefurnishing Retail": "家飾零售", "Hotel & Resort REITs": "飯店不動產信託", "Hotels, Resorts & Cruise Lines": "飯店與郵輪",
    "Household Appliances": "家電", "Household Products": "家用品", "Housewares & Specialties": "家用器皿", "Human Resource & Employment Services": "人力資源服務",
    "IT Consulting & Other Services": "資訊顧問服務", "Independent Power Producers & Energy Traders": "獨立發電與能源交易", "Industrial Conglomerates": "綜合工業集團",
    "Industrial Gases": "工業氣體", "Industrial Machinery & Supplies & Components": "工業機械與零組件", "Industrial REITs": "工業不動產信託",
    "Insurance Brokers": "保險經紀", "Integrated Oil & Gas": "綜合石油", "Integrated Telecommunication Services": "綜合電信", "Interactive Home Entertainment": "電玩遊戲",
    "Interactive Media & Services": "網路媒體與社群", "Internet Services & Infrastructure": "網路服務與雲端基礎設施", "Investment Banking & Brokerage": "投資銀行與券商",
    "Leisure Facilities": "休閒設施", "Leisure Products": "休閒用品", "Life & Health Insurance": "壽險與健康險", "Life Sciences Tools & Services": "生命科學工具與服務",
    "Managed Health Care": "健保管理", "Marine Transportation": "海運", "Metal, Glass & Plastic Containers": "包裝容器", "Mortgage REITs": "房貸不動產信託",
    "Motorcycle Manufacturers": "機車製造", "Movies & Entertainment": "影音娛樂", "Multi-Family Residential REITs": "住宅不動產信託", "Multi-Sector Holdings": "多角化控股",
    "Multi-Utilities": "綜合公用事業", "Multi-line Insurance": "綜合保險", "Office REITs": "辦公室不動產信託", "Office Services & Supplies": "辦公服務與用品",
    "Oil & Gas Drilling": "油氣鑽井", "Oil & Gas Equipment & Services": "油氣設備與服務", "Oil & Gas Exploration & Production": "油氣探勘與生產",
    "Oil & Gas Refining & Marketing": "煉油與銷售", "Oil & Gas Storage & Transportation": "油氣儲運", "Other Specialized REITs": "其他特殊不動產信託",
    "Other Specialty Retail": "其他專門零售", "Packaged Foods & Meats": "包裝食品與肉品", "Paper & Plastic Packaging Products & Materials": "紙與塑膠包裝", "Paper Products": "紙業",
    "Passenger Airlines": "航空公司", "Passenger Ground Transportation": "陸上客運", "Personal Care Products": "個人護理用品", "Pharmaceuticals": "製藥",
    "Property & Casualty Insurance": "產物保險", "Publishing": "出版", "Rail Transportation": "鐵路", "Real Estate Development": "不動產開發", "Real Estate Services": "不動產服務",
    "Regional Banks": "區域銀行", "Reinsurance": "再保險", "Renewable Electricity": "再生能源發電", "Research & Consulting Services": "研究與顧問服務", "Restaurants": "餐飲",
    "Retail REITs": "零售不動產信託", "Security & Alarm Services": "保全", "Self-Storage REITs": "倉儲不動產信託", "Semiconductor Materials & Equipment": "半導體設備與材料",
    "Semiconductors": "半導體", "Silver": "銀礦", "Single-Family Residential REITs": "獨棟住宅不動產信託", "Soft Drinks & Non-alcoholic Beverages": "飲料",
    "Specialized Consumer Services": "專門消費服務", "Specialized Finance": "專門金融", "Specialty Chemicals": "特用化學", "Steel": "鋼鐵", "Systems Software": "系統軟體",
    "Technology Distributors": "科技通路", "Technology Hardware, Storage & Peripherals": "電腦硬體與儲存設備", "Telecom Tower REITs": "通訊塔不動產信託",
    "Timber REITs": "林地不動產信託", "Tires & Rubber": "輪胎橡膠", "Tobacco": "菸草", "Trading Companies & Distributors": "貿易與經銷",
    "Transaction & Payment Processing Services": "支付處理", "Water Utilities": "自來水", "Wireless Telecommunication Services": "行動通訊",
}

# 券商的評等用字 → 五種（強力看好／看好／中立／看淡／強力看淡）；頁面寫「看好（Overweight）」
RATE = {"strong buy": "強力看好", "conviction buy": "強力看好", "top pick": "強力看好",
        "buy": "看好", "overweight": "看好", "outperform": "看好", "sector outperform": "看好", "market outperform": "看好", "outperformer": "看好",
        "positive": "看好", "accumulate": "看好", "add": "看好", "long-term buy": "看好",
        "neutral": "中立", "hold": "中立", "equal-weight": "中立", "equal weight": "中立", "market perform": "中立", "sector perform": "中立", "peer perform": "中立",
        "perform": "中立", "in-line": "中立", "in line": "中立", "sector weight": "中立", "market weight": "中立", "mixed": "中立", "fair value": "中立",
        "underweight": "看淡", "underperform": "看淡", "sector underperform": "看淡", "underperformer": "看淡", "reduce": "看淡", "negative": "看淡", "sell": "看淡",
        "strong sell": "強力看淡"}

# 內部人的職稱（Yahoo 有時截斷，用開頭比）
ROLE = [(r"^Officer and Director", "主管兼董事"), (r"^Director and Beneficial Owner", "董事、持股 10% 以上的大股東"), (r"^Beneficial Owner", "持股 10% 以上的大股東"),
        (r"^Chief Executive Officer", "執行長"), (r"^Chief Financial Officer", "財務長"), (r"^Chief Technology Officer", "技術長"), (r"^Chief Operating Officer", "營運長"),
        (r"^General Counsel", "法務長"), (r"^President", "總裁"), (r"^Chairman of the Board", "董事長"), (r"^Director", "董事"), (r"^(Senior )?Officer", "主管")]

# 同產業公司的中文名（台灣媒體常用的；有卡片的公司用持股簡介的名字，不在這裡）
NAME = {
    "AA": "美國鋁業", "ACN": "埃森哲", "ADBE": "奧多比", "ADI": "亞德諾", "ADSK": "歐特克", "AFG": "美國金融集團", "ALL": "好事達", "AKAM": "阿卡邁", "ALLY": "Ally 金融",
    "APH": "安費諾", "APO": "阿波羅全球管理", "BA": "波音", "BAH": "博思艾倫", "BIIB": "百健", "BIO": "伯樂", "BMY": "必治妥施貴寶",
    "BX": "黑石", "CB": "安達保險", "CDNS": "益華電腦", "CME": "芝商所", "COST": "好市多", "CRL": "查士利河實驗室",
    "CTSH": "高知特", "DG": "達樂", "DIS": "迪士尼", "DLTR": "美元樹", "ED": "聯合愛迪生", "EMR": "艾默生電氣", "ETN": "伊頓", "F": "福特汽車", "FISV": "費哲",
    "GD": "通用動力", "GE": "奇異航太", "GILD": "吉利德", "GLW": "康寧", "GM": "通用汽車", "GOOG": "Alphabet（C 股）", "GRMN": "Garmin", "HIG": "哈特福保險",
    "HPE": "慧與", "HPQ": "惠普", "INTC": "英特爾", "INTU": "財捷", "IT": "顧能", "JNJ": "嬌生", "LMT": "洛克希德馬丁", "LFUS": "力特", "M": "梅西百貨",
    "MCHP": "微芯科技", "MCO": "穆迪", "MPWR": "芯源系統", "MRK": "默沙東", "MSCI": "明晟", "MSI": "摩托羅拉系統", "MTD": "梅特勒-托利多", "ON": "安森美",
    "OMC": "宏盟集團", "ORCL": "甲骨文", "PCG": "太平洋瓦電", "PFE": "輝瑞", "PGR": "前進保險", "PNC": "PNC 金融", "PSX": "菲利普 66", "QCOM": "高通", 
    "RGLD": "皇家黃金", "RHI": "羅致恆富", "ROK": "洛克威爾自動化", "RTX": "雷神技術", "SMCI": "美超微", "SNDK": "晟碟", "SNPS": "新思科技", "SPGI": "標普全球", "STX": "希捷", "SWKS": "思佳訊",
    "SYF": "Synchrony 金融", "TGT": "目標百貨", "USB": "美國合眾銀行", "UTHR": "聯合治療", "VLO": "瓦萊羅能源", "VRSN": "威瑞信", "VRT": "維諦", "VRTX": "福泰製藥", "VSH": "威世科技",
    "WDC": "威騰電子", "WFC": "富國銀行", "WFRD": "威德福", "ZTS": "碩騰",
}


def gics(x: str | None) -> str | None:
    return GICS.get(x or "")


def rate(x: str | None) -> str | None:
    return RATE.get((x or "").strip().lower())


def role(x: str | None) -> str | None:
    return next((zh for pat, zh in ROLE if re.match(pat, x or "")), None)
