@echo off
echo ==========================================
echo 순천 미세먼지 예측 대시보드를 실행합니다...
echo 브라우저 창이 열릴 때까지 잠시만 기다려주세요!
echo ==========================================
".\.venv\Scripts\python.exe" -m streamlit run app.py
