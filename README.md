# pstagram: 해외 바이럴 참조 인스타 릴스 자동 제작 + 업로드

해외 "faceless 리메이크" 채널들이 실제로 쓰는 도구 조합을 그대로 자동화했습니다.

| 단계 | 도구 | 비용 |
|---|---|---|
| 1. 바이럴 발굴 | **Apify** (`clockworks/tiktok-scraper`, `apify/instagram-reel-scraper`) | 유료, 매달 $5 무료 크레딧 |
| 2. 원본 다운로드 | 스크레이퍼 직접 링크 → **yt-dlp** | 무료 |
| 3. 전사 | **OpenAI Whisper** | 유료 (분당 약 $0.006) |
| 4. 바이럴 분석 + 새 대본 | **GPT** (전사 + 캡션 + 키프레임 4장 비전 분석) | 유료 (릴스당 1~3센트) |
| 5. 내레이션 | **ElevenLabs** (`eleven_multilingual_v2`, 글자 단위 타임스탬프) | 유료 |
| 6. B-roll | **Pexels API** 세로 스톡 영상 | 무료 |
| 7. 편집 | **ffmpeg**: 1080x1920, 컷마다 줌인, Submagic/Hormozi 스타일 단어 강조 자막, 상단 훅 문구, 배경음악 덕킹 | 무료 |
| 8. 업로드 | **Instagram Graph API** (resumable 로컬 업로드, `is_ai_generated` 라벨) | 무료 |
| 스케줄 | **GitHub Actions** cron (매일 1개) | 무료 |

### 원본을 그대로 올리지 않는 이유
원본 영상이나 음성은 결과물에 들어가지 않습니다. GPT가 **왜 터졌는지**(훅 유형, 전개 구조, 감정 트리거)를 분석하고,
그 패턴으로 **새 한국어 대본**을 씁니다. 재업로드나 번역 더빙은 저작권 침해이고, 인스타의 "비오리지널 콘텐츠" 정책에 걸려
도달이 크게 줄어듭니다.

## 설치

```bash
pip install -r requirements.txt
sudo apt-get install -y ffmpeg fonts-noto-cjk   # macOS: brew install ffmpeg && 폰트 설치
cp .env.example .env                            # 키 채우기
python -m reels check                           # 설정 점검 (무료)
```

### 키 발급
- **Apify**: console.apify.com, Settings, API & Integrations
- **OpenAI**: platform.openai.com, API keys
- **ElevenLabs**: elevenlabs.io, Settings, API Keys. 한국어 음성은 Voice Library에서 "Korean"으로 검색해 Voice ID를 복사합니다.
  상업적 이용은 유료 플랜(Starter 이상)이 필요합니다.
- **Pexels**: pexels.com/api (무료)
- **Instagram** (무료지만 설정 단계가 많습니다)
  1. 인스타 계정을 **비즈니스 또는 크리에이터**로 전환하고 **페이스북 페이지에 연결**합니다.
  2. developers.facebook.com에서 앱을 만듭니다(유형: 비즈니스). Instagram 제품의 **Facebook 로그인** 방식을 추가합니다.
  3. Graph API Explorer에서 `instagram_basic`, `instagram_content_publish`, `pages_read_engagement`, `pages_show_list` 권한으로 토큰을 받고, **장기 토큰(60일)으로 교환**합니다.
     페이지 토큰을 쓰면 만료되지 않게 만들 수 있습니다.
  4. `GET /me/accounts?fields=instagram_business_account`로 `IG_USER_ID`(17841...)를 확인합니다.

  > 로컬 파일을 바로 올리는 resumable 업로드는 **Facebook 로그인 방식(graph.facebook.com)에서만** 지원됩니다.
  > Instagram 로그인 방식(graph.instagram.com)은 공개 URL에 영상을 호스팅해야 해서 이 프로젝트에서는 쓰지 않습니다.

## 사용법

```bash
python -m reels discover                 # 바이럴 후보 랭킹만 보기 (Apify 크레딧 사용)
python -m reels run --no-upload          # 발굴 → 제작만 (output/<시간>/final.mp4)
python -m reels upload output/<폴더>      # 확인 후 업로드
python -m reels run                      # 발굴 → 제작 → 업로드 전부 자동
python -m reels run --url https://www.tiktok.com/@x/video/123   # 특정 영상을 참조해서 제작
```

결과 폴더에는 `final.mp4`, `plan.json`(바이럴 분석, 대본, 캡션), `transcript.txt`, `subs.ass`, 원본 정보가 남습니다.
이미 쓴 원본과 게시 이력은 `data/state.json`에 쌓여서 같은 영상을 두 번 참조하지 않습니다.

### 채널 주제와 소스 바꾸기: `config/sources.json`
- `niche`: GPT가 대본을 쓸 때 맞출 채널 콘셉트
- `sources`: Apify 액터와 입력값 (해시태그, 참고할 해외 계정). 입력 형식은 각 액터 페이지의 Input 탭과 같습니다.
- `filters`: 최소 조회수, 길이, 최근 N일

순위 점수는 `조회수 × (1 + 10 × 참여율)`입니다. 참여율은 (좋아요 + 댓글×2 + 공유×3) / 조회수로 계산합니다.

### 배경음악
`assets/music/`에 저작권 문제 없는 mp3를 넣으면 릴스마다 하나를 랜덤으로 깔아줍니다(볼륨 `MUSIC_VOLUME`).
인스타 인기 음원은 API로 붙일 수 없어서, 트렌딩 사운드를 쓰려면 앱에서 직접 올려야 합니다.

## 매일 자동 실행 (GitHub Actions)
1. 저장소 Settings, Secrets and variables, Actions에 `.env`의 7개 키를 같은 이름으로 등록합니다.
2. `.github/workflows/reels.yml`이 **기본 브랜치에 있어야** cron이 돕니다(기본: 매일 19:43 KST).
3. Actions 탭, daily-reel, Run workflow로 수동 실행할 수도 있습니다(URL 지정이나 업로드 끄기 가능).
4. 만든 영상은 실행 결과의 Artifacts에서 14일간 내려받을 수 있습니다.

## 비용 감각 (릴스 1개)
- Apify TikTok 스크레이퍼: 결과 60개에 약 $0.1~0.3 (무료 크레딧 내)
- Whisper + GPT: 약 $0.01~0.03
- ElevenLabs: 약 250자, Starter($5/월, 3만 자)면 한 달에 100개 이상
- 나머지 무료

## 개발
```bash
python -m pytest -q      # 유료 API 호출 없는 단위 테스트 + ffmpeg 렌더 스모크 테스트
```
