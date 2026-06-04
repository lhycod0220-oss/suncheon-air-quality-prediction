import streamlit as st
import pandas as pd
import numpy as np
import joblib
import plotly.graph_objects as go
from datetime import datetime, timedelta
import requests
import warnings

warnings.filterwarnings('ignore')

# ==============================================================================
# 🔑 API KEY 설정 구역
# ==============================================================================
API_KEY = "a7aa2290a73043bee26e38c2cc486931afe309ec59aab8987ca7e9050e7f64cf"

# --- 페이지 기본 설정 ---
st.set_page_config(page_title="순천 미세먼지 예측 대시보드", page_icon="🍃", layout="wide")

# --- 커스텀 CSS (프리미엄 UI) ---
st.markdown("""
<style>
    .stApp { background-color: #0E1117; color: #FAFAFA; }
    h1, h2, h3 { font-family: 'Pretendard', sans-serif; font-weight: 700; }
    div[data-testid="metric-container"] {
        background: linear-gradient(145deg, #1A1F2B, #12151D);
        border: 1px solid #2B3344;
        border-radius: 12px; padding: 20px;
        box-shadow: 0 4px 6px rgba(0,0,0,0.3);
        transition: transform 0.2s;
    }
    div[data-testid="metric-container"]:hover { transform: translateY(-3px); border-color: #4CAF50; }
    .status-badge { padding: 5px 12px; border-radius: 20px; font-weight: bold; font-size: 0.9rem; margin-top: 10px; display: inline-block;}
    .status-good { background-color: rgba(76, 175, 80, 0.2); color: #4CAF50; border: 1px solid #4CAF50; }
    .status-normal { background-color: rgba(33, 150, 243, 0.2); color: #2196F3; border: 1px solid #2196F3; }
    .status-bad { background-color: rgba(255, 152, 0, 0.2); color: #FF9800; border: 1px solid #FF9800; }
    .status-verybad { background-color: rgba(244, 67, 54, 0.2); color: #F44336; border: 1px solid #F44336; }
    .stTabs [data-baseweb="tab-list"] { gap: 24px; }
    .stTabs [data-baseweb="tab"] { height: 50px; white-space: pre-wrap; font-size: 1.1rem; padding: 0 20px; }
</style>
""", unsafe_allow_html=True)

# --- 상태 뱃지 렌더링 함수 ---
def get_pm10_status_badge(value):
    if pd.isna(value): return "<span class='status-badge'>데이터 없음</span>"
    if value <= 30: return f"<span class='status-badge status-good'>🟢 좋음 ({value:.1f})</span>"
    elif value <= 80: return f"<span class='status-badge status-normal'>🔵 보통 ({value:.1f})</span>"
    elif value <= 150: return f"<span class='status-badge status-bad'>🟠 나쁨 ({value:.1f})</span>"
    else: return f"<span class='status-badge status-verybad'>🔴 매우 나쁨 ({value:.1f})</span>"

def get_pm10_level_text(value):
    if value <= 30: return "좋음"
    elif value <= 80: return "보통"
    elif value <= 150: return "나쁨"
    else: return "매우나쁨"

# --- 가상 데이터 생성기 (7일) ---
def generate_mock_data():
    now = datetime.now().replace(minute=0, second=0, microsecond=0)
    # 과거 24시간 + 현재 1시간 + 미래 168시간(7일) = 193시간
    times = [now + timedelta(hours=i) for i in range(-24, 169)]
    n_hours = len(times)
    
    # 임의의 주기적인 패턴 생성
    base_pm10 = 35 + np.sin(np.linspace(0, 10*np.pi, n_hours)) * 15
    
    df = pd.DataFrame({
        '시간': times,
        'SO2': np.random.uniform(0.001, 0.003, n_hours),
        'CO': np.random.uniform(0.3, 0.4, n_hours),
        'O3': np.random.uniform(0.03, 0.06, n_hours),
        'NO2': np.random.uniform(0.01, 0.02, n_hours),
        'PM25': base_pm10 * 0.5 + np.random.normal(0, 3, n_hours), 
        '기온(°C)': 15 + np.sin(np.linspace(0, 7*np.pi, n_hours)) * 8, 
        '강수량(mm)': np.zeros(n_hours),
        '풍속(m/s)': np.random.uniform(1, 4, n_hours),
        '풍향(16방위)': np.random.choice([90, 180, 270, 360], n_hours),
        '습도(%)': 50 + np.sin(np.linspace(0, 7*np.pi, n_hours)) * 20,
        'PM10_Actual': base_pm10 + np.random.normal(0, 4, n_hours),
        '날씨': ['☀️ 맑음'] * n_hours
    })
    
    # 미래 시간대(인덱스 25부터)의 실제 관측치는 NaN으로 설정 (예측을 위해)
    df.loc[25:, 'PM10_Actual'] = np.nan 
    return df

# --- 기상청 단기예보 파싱 도우미 함수 ---
def get_kma_base_datetime(now):
    base_times = [2, 5, 8, 11, 14, 17, 20, 23]
    hour = now.hour
    base_date = now.strftime('%Y%m%d')
    base_time = None
    for bt in reversed(base_times):
        if hour >= bt + 1:
            base_time = f"{bt:02d}00"
            break
    if base_time is None:
        base_date = (now - timedelta(days=1)).strftime('%Y%m%d')
        base_time = "2300"
    return base_date, base_time

def fetch_kma_forecast(api_key):
    now = datetime.now()
    base_date, base_time = get_kma_base_datetime(now)
    url = "http://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getVilageFcst"
    decoded_key = requests.utils.unquote(api_key)
    params = {
        "serviceKey": decoded_key, "pageNo": "1", "numOfRows": "1000",
        "dataType": "JSON", "base_date": base_date, "base_time": base_time,
        "nx": "70", "ny": "70" # 순천시 기준
    }
    res = requests.get(url, params=params, timeout=5)
    items = res.json()['response']['body']['items']['item']
    
    forecast_dict = {}
    for it in items:
        dt_str = it['fcstDate'] + it['fcstTime']
        dt = datetime.strptime(dt_str, '%Y%m%d%H%M')
        if dt not in forecast_dict:
            forecast_dict[dt] = {}
        forecast_dict[dt][it['category']] = it['fcstValue']
        
    rows = []
    for dt, vals in forecast_dict.items():
        pcp = vals.get('PCP', '강수없음')
        try:
            pcp_val = 0.0 if pcp in ['강수없음', '적설없음'] else float(pcp.replace('mm', '').strip())
        except:
            pcp_val = 0.0
            
        sky = vals.get('SKY', '1')
        pty = vals.get('PTY', '0')
        if pty == '0':
            if sky == '1': weather_str = '☀️ 맑음'
            elif sky == '3': weather_str = '⛅ 구름많음'
            elif sky == '4': weather_str = '☁️ 흐림'
            else: weather_str = '☀️ 맑음'
        elif pty == '1': weather_str = '🌧️ 비'
        elif pty == '2': weather_str = '🌨️ 비/눈'
        elif pty == '3': weather_str = '❄️ 눈'
        elif pty == '4': weather_str = '🌦️ 소나기'
        else: weather_str = '❓ 알수없음'
        
        rows.append({
            '시간': dt, '기온(°C)': float(vals.get('TMP', 20)), '습도(%)': float(vals.get('REH', 50)),
            '풍속(m/s)': float(vals.get('WSD', 2.0)), '풍향(16방위)': float(vals.get('VEC', 0)), '강수량(mm)': pcp_val,
            '날씨': weather_str
        })
    return pd.DataFrame(rows)

# --- API 연동 통합 메인 함수 ---
def fetch_realtime_data():
    if API_KEY == "여기에_발급받은_인증키를_입력하세요" or API_KEY == "":
        return generate_mock_data(), False, "API 키가 입력되지 않았습니다."
        
    try:
        # [1] 에어코리아 호출 (최근 24시간)
        air_url = "http://apis.data.go.kr/B552584/ArpltnInforInqireSvc/getMsrstnAcctoRltmMesureDnsty"
        decoded_key = requests.utils.unquote(API_KEY)
        air_params = {
            "serviceKey": decoded_key, "returnType": "json", "numOfRows": "24",
            "pageNo": "1", "stationName": "장천동", "dataTerm": "DAILY", "ver": "1.3"
        }
        air_res = requests.get(air_url, params=air_params, timeout=5)
        air_data = air_res.json()['response']['body']['items']
        
        # [2] 기상청 단기예보(약 3일치) 호출
        kma_success = False
        kma_msg = "기상청 예보 수집 대기"
        df_kma = None
        try:
            df_kma = fetch_kma_forecast(API_KEY)
            if not df_kma.empty:
                kma_success = True
                kma_msg = "성공"
        except Exception as e:
            kma_msg = f"기상청 오류발생 ({str(e)}) - 날씨는 가상데이터로 대체됨"
            
        # 데이터 병합 (Hybrid 방식)
        if len(air_data) > 0:
            df_live = generate_mock_data() # 7일치 가상 데이터 베이스라인 생성
            
            # 1) 에어코리아: 과거 24시간 미세먼지 덮어씌우기
            for i, item in enumerate(air_data[:24]):
                idx = 24 - i
                if item['pm10Value'] != '-': df_live.loc[idx, 'PM10_Actual'] = float(item['pm10Value'])
                if item['so2Value'] != '-': df_live.loc[idx, 'SO2'] = float(item['so2Value'])
                if item['coValue'] != '-': df_live.loc[idx, 'CO'] = float(item['coValue'])
                if item['o3Value'] != '-': df_live.loc[idx, 'O3'] = float(item['o3Value'])
                if item['no2Value'] != '-': df_live.loc[idx, 'NO2'] = float(item['no2Value'])
                if item['pm25Value'] != '-': df_live.loc[idx, 'PM25'] = float(item['pm25Value'])
                
            # 2) 기상청: 미래 3일(및 현재) 날씨 예보 덮어씌우기
            if kma_success and df_kma is not None:
                for idx, row in df_live.iterrows():
                    match = df_kma[df_kma['시간'] == row['시간']]
                    if not match.empty:
                        df_live.loc[idx, '기온(°C)'] = match.iloc[0]['기온(°C)']
                        df_live.loc[idx, '습도(%)'] = match.iloc[0]['습도(%)']
                        df_live.loc[idx, '풍속(m/s)'] = match.iloc[0]['풍속(m/s)']
                        df_live.loc[idx, '풍향(16방위)'] = match.iloc[0]['풍향(16방위)']
                        df_live.loc[idx, '강수량(mm)'] = match.iloc[0]['강수량(mm)']
                        df_live.loc[idx, '날씨'] = match.iloc[0]['날씨']
                        
            return df_live, True, f"데이터 연동 완료 (에어코리아: 성공 / 기상청: {kma_msg})"
        else:
            return generate_mock_data(), False, "API 응답에 대기질 데이터가 없습니다."
            
    except Exception as e:
        return generate_mock_data(), False, f"API 연동 중 오류 발생: {str(e)}"


# --- 메인 헤더 ---
st.markdown("<h1>🍃 순천시 실시간 대기질 AI 예측 대시보드</h1>", unsafe_allow_html=True)
st.markdown("<p style='color: #A0AEC0;'>기상청 예보와 에어코리아 데이터를 융합한 딥러닝 기반 실시간 및 주간 PM10 예측 시스템</p>", unsafe_allow_html=True)

# 모델 로드
@st.cache_resource
def load_model():
    try: return joblib.load('lightgbm_pm10_model.pkl')
    except: return None
model = load_model()

if model is None:
    st.error("❌ AI 모델(`lightgbm_pm10_model.pkl`)을 찾을 수 없습니다.")
else:
    with st.spinner("데이터 수집 및 인공지능 주간 예측 수행 중... (약 2~5초 소요)"):
        df_live, is_api_success, msg = fetch_realtime_data()
        
        # 공통 Feature Engineering
        df_live['month'] = df_live['시간'].dt.month
        df_live['day'] = df_live['시간'].dt.day
        df_live['hour'] = df_live['시간'].dt.hour
        df_live['dayofweek'] = df_live['시간'].dt.dayofweek
        df_live['측정소코드'] = 336132
        df_live['지점'] = 174
        
        now_idx = 24 # 현재 시간 인덱스
        
        # 연쇄 예측 (Recursive Prediction) 로직
        df_live['PM10_Predicted'] = np.nan
        # 과거 ~ 현재까지는 실제 관측치(결측 시 ffill 적용)로 채움
        df_live.loc[:now_idx, 'PM10_Predicted'] = df_live.loc[:now_idx, 'PM10_Actual'].ffill().fillna(40)
        
        df_live['PM10_lag1'] = np.nan
        df_live['PM10_lag24'] = np.nan
        
        features = ['측정소코드', 'SO2', 'CO', 'O3', 'NO2', 'PM25', '지점', '기온(°C)', '강수량(mm)', '풍속(m/s)', '풍향(16방위)', '습도(%)', 'month', 'day', 'hour', 'dayofweek', 'PM10_lag1', 'PM10_lag24']
        
        for i in range(len(df_live)):
            # Lag 1시간 전 데이터 세팅 (이전 루프에서 예측한 값이 사용됨)
            if i > 0:
                df_live.loc[i, 'PM10_lag1'] = df_live.loc[i-1, 'PM10_Predicted']
            else:
                df_live.loc[i, 'PM10_lag1'] = 40
                
            # Lag 24시간 전 데이터 세팅
            if i >= 24:
                df_live.loc[i, 'PM10_lag24'] = df_live.loc[i-24, 'PM10_Predicted']
            else:
                df_live.loc[i, 'PM10_lag24'] = 40
                
            # 미래 시간에 대해서는 AI 예측 수행
            if i > now_idx:
                row_features = df_live.loc[[i], features]
                pred = model.predict(row_features)[0]
                df_live.loc[i, 'PM10_Predicted'] = pred
                
        # -------------------------------------------------------------
        # UI 탭 분리
        # -------------------------------------------------------------
        tab1, tab2, tab3 = st.tabs(["📅 일 (Daily)", "📆 주 (Weekly)", "💡 오늘의 추천"])
        
        # === 탭 1: 일 (Daily) ===
        with tab1:
            st.markdown("### 🔍 실시간 현재 상태 및 48시간 트렌드")
            
            current_pm10 = df_live.loc[now_idx, 'PM10_Actual']
            if pd.isna(current_pm10): current_pm10 = df_live.loc[now_idx, 'PM10_Predicted'] 
            tomorrow_pm10 = df_live.loc[now_idx + 12, 'PM10_Predicted'] # 12시간 뒤
            
            # 상단 4개 요약 메트릭
            col1, col2, col3, col4 = st.columns(4)
            current_weather = df_live.loc[now_idx, '날씨']
            if pd.isna(current_weather): current_weather = '☀️ 맑음'
            
            with col1: st.metric("순천시 실시간 날씨", f"{df_live.loc[now_idx, '기온(°C)']:.1f} °C", f"{current_weather}", delta_color="off")
            with col2: st.metric("현재 습도 / 풍속", f"{df_live.loc[now_idx, '습도(%)']:.0f}%", f"{df_live.loc[now_idx, '풍속(m/s)']:.1f} m/s")
            with col3: 
                st.markdown("**현재 미세먼지(PM10)**")
                st.markdown(get_pm10_status_badge(current_pm10), unsafe_allow_html=True)
            with col4: 
                st.markdown("**내일 예측(12시간 뒤)**")
                st.markdown(get_pm10_status_badge(tomorrow_pm10), unsafe_allow_html=True)
                
            st.markdown("<br>", unsafe_allow_html=True)
            
            # 실시간 48시간 그래프 (과거 24h + 미래 24h)
            fig = go.Figure()
            past_df = df_live.iloc[now_idx-24:now_idx+1]
            fig.add_trace(go.Scatter(x=past_df['시간'], y=past_df['PM10_Actual'], mode='lines+markers', name='실제 관측치', line=dict(color='#00E5FF', width=3)))
            future_df_short = df_live.iloc[now_idx:now_idx+25]
            fig.add_trace(go.Scatter(x=future_df_short['시간'], y=future_df_short['PM10_Predicted'], mode='lines', name='AI 내일 예측', line=dict(color='#FF3D00', width=3, dash='dash')))
            
            fig.add_vline(x=df_live.loc[now_idx, '시간'], line_width=2, line_dash="solid", line_color="rgba(255,255,255,0.4)")
            fig.update_layout(paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)', font=dict(color='#E2E8F0'), margin=dict(l=0, r=0, t=30, b=0))
            st.plotly_chart(fig, use_container_width=True)

        # === 탭 2: 주 (Weekly) ===
        with tab2:
            st.markdown("### 📆 7일 주간 예측 리포트")
            st.markdown("<p style='color: #A0AEC0;'>기상청 예보 및 자체 AI 연쇄 예측을 활용한 7일간의 날씨와 미세먼지 동향입니다.</p>", unsafe_allow_html=True)
            
            # 오늘 포함 7일 데이터 필터링
            future_7d_df = df_live.iloc[now_idx:now_idx+168].copy()
            future_7d_df['날짜'] = future_7d_df['시간'].dt.date
            future_7d_df['요일'] = future_7d_df['시간'].dt.strftime('%A')
            day_map = {'Monday': '월', 'Tuesday': '화', 'Wednesday': '수', 'Thursday': '목', 'Friday': '금', 'Saturday': '토', 'Sunday': '일'}
            
            # 요일별 집계
            daily_stats = []
            for date, group in future_7d_df.groupby('날짜'):
                avg_temp = group['기온(°C)'].mean()
                avg_pm10 = group['PM10_Predicted'].mean()
                # 최빈값으로 하루 대표 날씨 결정
                weather_mode = group['날씨'].mode()
                weather_icon = weather_mode.iloc[0] if not weather_mode.empty else '☀️ 맑음'
                
                day_kr = day_map.get(group['요일'].iloc[0], '')
                daily_stats.append({
                    '날짜': f"{date.month}/{date.day} ({day_kr})",
                    '기온': f"{avg_temp:.1f} °C",
                    '날씨': weather_icon,
                    'PM10': avg_pm10
                })
            
            # UI 리스트 형태로 출력
            for stat in daily_stats:
                col_d1, col_d2, col_d3, col_d4 = st.columns([1, 1, 1, 2])
                with col_d1: st.markdown(f"**{stat['날짜']}**")
                with col_d2: st.markdown(f"🌡️ {stat['기온']}")
                with col_d3: st.markdown(f"{stat['날씨']}")
                with col_d4: st.markdown(get_pm10_status_badge(stat['PM10']), unsafe_allow_html=True)
                st.divider()
                
        # === 탭 3: 오늘의 추천 (Recommendation) ===
        with tab3:
            st.markdown("### 💡 오늘 순천에서 뭐 할까? (AI 맞춤형 활동 추천)")
            st.write("실시간 미세먼지와 날씨 데이터를 분석하여 최적의 야외/실내 활동 장소를 추천합니다.")
            
            current_pm10 = df_live.loc[now_idx, 'PM10_Actual']
            if pd.isna(current_pm10): current_pm10 = df_live.loc[now_idx, 'PM10_Predicted'] 
            current_weather = df_live.loc[now_idx, '날씨']
            if pd.isna(current_weather): current_weather = '☀️ 맑음'
            
            is_rain_snow = '비' in current_weather or '눈' in current_weather or '소나기' in current_weather
            pm_level = get_pm10_level_text(current_pm10)
            
            st.markdown(f"##### 📍 현재 상태 분석")
            st.markdown(f"> 날씨: **{current_weather}** &nbsp; | &nbsp; 미세먼지: **{pm_level} ({current_pm10:.1f} ㎍/㎥)**")
            st.markdown("<br>", unsafe_allow_html=True)
            
            if is_rain_snow:
                st.info("#### 🌧️ 현재 순천에 비/눈이 오고 있어요!\n\n야외 활동보다는 분위기 있는 실내 활동을 추천합니다.\n- 🏛️ **순천 기적의 도서관**에서 독서 타임\n- 🖼️ **순천 뿌리깊은나무박물관** 관람\n- ☕ **조례동 예쁜 카페**에서 빗소리 감상하며 휴식")
            else:
                if pm_level in ["좋음", "보통"]:
                    st.success("#### 🟢 공기가 맑고 쾌적합니다!\n\n야외 활동을 즐기기 완벽한 날씨입니다. 아름다운 순천의 자연을 만끽해 보세요.\n- 🌷 **순천만 국가정원**: 세계의 다양한 정원 산책하기\n- 🌾 **순천만 습지**: 탁 트인 갈대밭에서 예쁜 사진 남기기\n- 🏃 **조례호수공원**: 가벼운 조깅이나 반려동물과 산책")
                else:
                    st.warning("#### 🟠 미세먼지 수치가 조금 높습니다.\n\n호흡기를 위해 과격한 야외 운동은 피하시고, 외출 시 꼭 마스크를 착용해 주세요.\n- 🚗 **와온해변 드라이브**: 차 안에서 안전하게 바라보는 멋진 일몰\n- 🛖 **낙안읍성 민속마을**: 가볍게 한 바퀴 둘러보는 여유로운 산책\n- 🛒 실내 대형 마트나 복합문화공간 방문")

