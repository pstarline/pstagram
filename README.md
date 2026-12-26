# pstagram: 해외 outlier 릴스의 공식만 빌려 한국어 릴스를 자동으로 만들고 올리기

[instagram-agent-skill](https://github.com/Jakeschincariol/instagram-agent-skill)(MIT)을 최우선으로 쓰고,
외부 API 없이 로컬에서 돈다. 글은 Claude 가 스킬 절차대로 쓰고, 계산·음성·렌더는 로컬 도구가 한다.

| 단계 | 하는 일 | 도구 | 외부 API |
|---|---|---|---|
| 리서치 (주 1회) | 지정 계정만 읽고 **계정 중앙값 대비 배수(outlier)** 로 순위, 첫 3초 훅 전사, 공식 분류 | `/ig-viral` + 스킬 `swipe.py` + yt-dlp + 로컬 Whisper | 없음 |
| 참조 고르기 | 아직 안 쓴 1위 outlier, 원본 전사본은 분석용으로만 | `python -m reels next` | 없음 |
| 대본 | 훅 3개(서로 다른 공식) → 채점 → 비트 시트 → 화면 카드 | `/ig-reel` + 스킬 `hookscore.py`, `hooks.json` (26개 공식) | 없음 (Claude) |
| 캡션 | 125자 미리보기, 요청 1개, 해시태그 5개 상한, 휴머나이저 | `/ig-caption`, `/ig-human` + 스킬 `humanize.py` | 없음 |
| 음성 | 비트별 합성 → Whisper 로 발음 검증·단어 타이밍 | **Supertonic 3** (Supertone, 로컬 ONNX, 한국어) | 없음 |
| 화면 | 내 클립(`assets/broll/`) → 없으면 로컬 생성 배경, 4초 넘는 비트는 컷 추가 | ffmpeg | 없음 (Pexels 는 키 있을 때만) |
| 편집 | 1080x1920, 훅 카드 첫 프레임, Submagic 스타일 단어 강조 자막, 인스타 UI 안전 영역 | ffmpeg + ASS | 없음 |
| 게시 | 리얼스 업로드 + AI 라벨 + `instagram/log.md` 기록 | 인스타 **공식** Graph API | 인스타만 |

전체 순서는 [`.claude/skills/reel-daily/SKILL.md`](.claude/skills/reel-daily/SKILL.md). Claude Code 에서
"오늘 릴스 만들어" 라고 하면 이 스킬이 돈다.

## 지켜지는 규칙 (스킬에서 온 것)
- **공식만 빌린다.** 원본 문장·사연·수치 복사와 번역 금지. 원본 영상은 분석 후 삭제.
- **사실을 지어내지 않는다.** `{{placeholder}}` 가 남은 대본은 빌드가 거부.
- **훅 3초 이내, 비트 4초 이내, 마지막 줄이 훅으로 루프**: 실제 합성 음성 길이로 검사.
- **해시태그 5개 상한** (2025-12-18 변경), 캡션 요청은 하나.
- **리서치는 크롤링이 아니다**: 계정 12개, 계정당 40개 상한, 요청 사이 대기, 주 1회.
  인스타는 로그인 없이 조회수를 볼 수 없어서 스킬 문서대로 TikTok/YouTube Shorts 공개 데이터만 쓴다.
- **AI 표기**: Supertonic 라이선스(OpenRAIL-M)가 기계 생성 표기를 요구해서, 캡션 문구와 인스타 'AI 정보' 라벨이 항상 붙는다.

## 한국어 대응 (스킬 도구는 영어 정규식 기반)
- `hookscore.py`: 각 훅의 **영어 직역(gloss_en)** 으로 채점. 참조 원본 훅은 원래 영어라 그대로.
- `beats.py`(wpm 추정) 대신 실제 합성 음성의 길이로 타이밍 검사.
- `caption.py` 는 한글 해시태그·숫자를 못 읽어서, 같은 검사 항목을 `reels/skilltools.py` 에 한국어로 구현.
- `humanize.py` 의 보이지 않는 문자·타이포 정리는 언어와 무관해서 그대로 사용.

## 설치
```bash
pip install -r requirements.txt
sudo apt-get install -y ffmpeg fonts-noto-cjk fonts-nanum
ln -sfn "$PWD/instagram" ~/.claude/instagram   # 스킬들이 voice.md, swipe.md, log.md 를 여기서 읽음
python -m reels check
```
첫 실행 때 Supertonic 모델(약 400MB)과 Whisper small(약 460MB)을 Hugging Face 에서 한 번 받는다.

## 명령
```bash
python -m reels research          # /ig-viral → instagram/swipe.md (config/accounts.json 의 계정들)
python -m reels next              # 오늘의 참조 + 작업 폴더
python -m reels preview output/<폴더> # 전체 렌더 전 승인용 핵심 프레임 + 겹침 검사 (carry 장면)
python -m reels build output/<폴더> # plan.json (Claude 작성) → 채점 → 음성 → 렌더 → 리포트
python -m reels publish output/<폴더>
```

## 설정
- `config/accounts.json`: /ig-viral 대상 계정. 직접 경쟁 4, 인접 분야 4, 큰 계정 2~4. **내 계정 규모의 10배 이내**가 따라 하기 좋다.
- `instagram/voice.md`: 채널 목소리. 모든 스킬이 읽는다. 지금은 가정으로 채운 첫 버전.
- `assets/broll/`: 직접 찍은 세로 클립 (파일명 = 키워드). `assets/music/`: 저작권 문제없는 배경음악.
- `.env`: `IG_USER_ID`, `IG_ACCESS_TOKEN` (게시할 때만). 발급은 Facebook 로그인 방식(graph.facebook.com),
  권한 `instagram_basic`, `instagram_content_publish`, `pages_read_engagement`.

## Muse·Claude 그룹 채팅
Meta Muse 와 Claude 가 한 방에서 번갈아 말하고, 나도 끼어들 수 있다. 릴스 파이프라인과 별개이며,
**유료 외부 API 두 개**를 쓴다. `.env` 에 `ANTHROPIC_API_KEY` 와 `MODEL_API_KEY`(https://dev.meta.ai)를 넣는다.
```bash
python -m group talk "릴스 훅은 질문형이 나을까, 단정형이 나을까?"   # 6마디 대화
python -m group talk "나는 단정형이 좋던데"      # 끼어들고 이어서 대화
python -m group talk --turns 10                # 말 없이 이어서
python -m group talk "새 주제" --room 주식 --first muse
python -m group show --room 주식
```

**채팅 화면**: `python -m group web` 을 실행하고 출력된 주소를 연다. 대화 중에도 바로 끼어들 수 있다.
휴대폰에서 열려면 PC 에서 `python -m group web --lan` 을 켜고 같은 와이파이에서 두 번째 주소로 접속한다.
주소 끝의 `#k=...` 는 접속 열쇠(`GROUP_WEB_KEY` 로 고정하지 않으면 실행할 때마다 바뀜)이니 남에게 보내지 말 것. 암호화되지 않은 HTTP 라 공용 와이파이에서는 `--lan` 을 쓰지 않는다.

**PC 없이 폰만으로 쓰기**: 네이버 클라우드 서버 + Tailscale 설치는 [`deploy/ncloud/README.md`](deploy/ncloud/README.md).

대화는 `output/groups/<방>.jsonl` 에 저장된다(git 제외). 방의 전체 대화가 매번 두 회사 API 로 전송되니
개인정보는 쓰지 말 것. 대화가 길수록 한 마디 비용이 늘어서, 주제가 바뀌면 새 방을 쓰는 편이 싸다.

## 테스트
```bash
python -m pytest -q    # 외부 API 없이, 설치된 스킬 도구를 실제로 호출
```
