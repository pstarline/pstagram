---
name: reel-daily
description: >-
  pstagram 의 하루치 릴스를 처음부터 끝까지 만든다 - 해외 outlier 릴스 하나를 골라 공식(formula)만 빌리고,
  /ig-reel 절차로 한국어 대본을 쓰고, 로컬 음성/화면으로 렌더하고, 인스타에 게시한다. "오늘 릴스 만들어",
  "릴스 하나 올려", "daily reel", 예약 실행 세션이 이 프로젝트를 열었을 때 사용.
---

# reel-daily

이 프로젝트의 모든 글쓰기는 설치된 instagram-agent-skill 을 따른다. 우선순위:
`/ig-viral` → `/ig-reel` → `/ig-caption` → `/ig-human`. 이 파일은 그 순서와, 한국어·자동화에 맞게
바꾼 부분만 적는다. 각 스킬의 규칙과 이 파일이 충돌하면 **스킬 규칙이 이긴다**. 단 두 가지는 예외:
(1) 한국어로 쓴다, (2) 사용자가 촬영하는 대신 로컬 AI 음성으로 렌더한다.

외부 API 는 쓰지 않는다. 글은 Claude(당신)가 쓰고, 계산·음성·렌더는 로컬 도구가 한다.
유일한 예외는 인스타 공식 게시 API.

## 0. 준비 (매번)

```bash
python -m reels check
```
`instagram/voice.md` 가 없으면 `instagram/voice.template.md` 를 채워서 만든다. 채널 콘셉트는
config/accounts.json 의 계정들과 instagram/log.md 에서 추론하고, 모르면 "20~30대 직장인 자기계발"로
두고 사용자에게 알린다. `~/.claude/instagram` 은 `instagram/` 을 가리켜야 한다
(`ln -sfn "$PWD/instagram" ~/.claude/instagram`).

## 1. 리서치 (/ig-viral) - 주 1회만

`data/research/swipe.json` 이 7일보다 오래됐거나 없을 때만:
```bash
python -m reels research
```
/ig-viral 4단계대로 결과를 읽는다: 상위 1/3 에 많은 공식, 상하위 구조 차이, unclassified 훅.
표본이 작으면(40개 미만) 작다고 말한다. 계정 목록 수정은 사용자 승인 후에만.

## 2. 오늘의 참조 하나

```bash
python -m reels next
```
작업 폴더, 원본 메타데이터(outlier 배수, 공식, 첫 3초 훅), 원본 전사본이 나온다.
**공식만 빌린다.** 원본의 문장, 예시, 사연, 수치를 옮기지 않는다. 번역도 금지.
분석할 것: 훅 공식, 훅 이후 7초 안의 stake, 비트 수와 길이, payoff 위치, 마지막 ask.

## 3. 대본 (/ig-reel)

/ig-reel 의 루프를 그대로 하되 한국어로:

1. `instagram/voice.md`, `instagram/swipe.md`, `.claude/skills/ig-reel/hooks.json` 을 읽는다.
2. **훅 3개**: 서로 다른 공식 3개 (참조 원본의 공식 1개 + 스와이프에서 잘 되는 공식 2개).
   각각 `spoken`(말), `onscreen`(6단어 이하 카드), `gloss_en`(점수용 영어 직역, 의역 금지).
3. 점수는 build 가 `hookscore.py` 로 매긴다. 50 미만이 1등이면 훅을 다시 쓴다.
4. 비트: HOOK(0~2s) → STAKE(~7s) → BODY(한 비트 한 생각) → PAYOFF → LOOP(훅의 단어를 다시).
   총 25~40초, 비트 6~9개. 한 문장이 4초를 넘으면 쪼갠다.
5. 한국어 낭독 규칙: 말하는 문장(text)에는 **숫자 기호를 쓰지 않는다** ("3개" → "세 개",
   "5분" → "오 분"). 화면 카드(onscreen)에는 숫자를 쓴다. 영어 단어는 한글 발음으로.
6. 사실을 지어내지 않는다. 통계·연구·사례·수익이 필요하면 일반론으로 쓰거나 빼라.
   `{{placeholder}}` 가 남은 plan 은 build 가 거부한다.
7. visual: 비트마다 2~4개 영어 단어 (assets/broll 파일명 매칭용, 예: "phone bed night").

## 4. 캡션 (/ig-caption → /ig-human)

- 첫 줄이 125자 안에서 끝나고, 더보기 전에 구체적인 것(숫자, 이름)이 보이게.
- 요청은 하나 (댓글 키워드 / 저장 / 팔로우 중 하나).
- 해시태그는 **최대 5개** (2025-12-18 부터 상한). 본문이 아니라 `hashtags` 배열에.
- AI 음성 표기 문구는 build 가 자동으로 붙인다 (Supertonic 라이선스 의무). 직접 쓰지 않는다.
- 쓴 뒤 /ig-human 기준으로 다시 읽는다: 상투어, 기계적 3단 나열, "단순히 X가 아니라 Y" 금지.

## 5. plan.json 작성 → 빌드

작업 폴더에 `plan.json` 을 쓴다. 형식은 `reels/build.py` 맨 위 docstring.
첫 비트의 text 는 고른 훅의 spoken 과 같아야 하고, onscreen 은 그 훅의 onscreen.

```bash
python -m reels build output/<폴더>
```
리포트의 WARN 을 모두 고치고 다시 빌드한다:
- 훅 3초 초과 → 훅을 줄인다
- 발음 의심 → 그 문장을 다르게 쓴다 (숫자, 영어, 줄임말이 주원인)
- 루프 없음 → 마지막 문장에 훅의 단어를 넣는다
- 캡션 lint FAIL → 고친다

`final.mp4` 에서 프레임 2~3장을 뽑아 직접 본다 (자막 겹침, 안전 영역, 가독성):
```bash
ffmpeg -v error -ss 1 -i output/<폴더>/final.mp4 -frames:v 1 -vf scale=540:-2 /tmp/f1.png
```

## 6. 게시

```bash
python -m reels publish output/<폴더>
```
- IG 자격 증명이 없으면 게시하지 않고 "제작 완료, 게시 대기"로 끝낸다.
- 하루 1개. `instagram/log.md` 에 오늘 날짜가 이미 있으면 게시하지 않는다.
- 게시 후 `data/state.json`, `instagram/log.md` 를 커밋하고 푸시한다 (output/ 은 커밋하지 않음).

## 7. 보고

마지막에 /ig-reel 의 REEL READY 블록 형식으로: 참조한 원본(계정, 배수, 공식), 고른 훅과 점수,
길이, WARN 처리 내역, 게시 링크 또는 미게시 사유.

## 화면: 2D 플랫 장면 (기본, 스타일 기준)
사용자가 정한 스타일(2026-12-25): 남색 밤 배경, 표정 있는 막대 캐릭터, 금색 글로우 강조, 금색 테두리 말풍선,
고정 카메라, 상단 고정 제목, 노란 숫자 라벨. 기준 이미지의 **그림 스타일만** 따르고 이야기·소품은 베끼지 않는다.
plan.json 에 `carry` 를 넣으면 `reels/carry.py` 가 그린다 (pycairo, 로컬, 37초 영상에 몇 분 이내).
- 비트마다 `act`: hook → task → backlog → plans → refuse → explain → counter → deal → sentence → silence → same → ask.
- `carry`: `title`(두 줄, `*별표*` 안은 금색), `ask1`, `yes`, `ask2`, `soft`, `reasons`([이유, 풀어주는 말] 3개),
  `give_in`, `one`(남는 한 문장), `cta`(두 줄).
- `vanish`(`reels/vanish.py`, '사라짐': 알림이 쌓이는 방 → 이불 → 달력 → 창가의 달). 비트마다 `act`:
  hook → late → notmean → delay → weary → quiet → notcold → rest → charge. 값: `title`, `messages`(알림 문구, 겹치지 않게 18개),
  `reply`, `later`(5개), `calendar`, `muted`, `charging`, `cta`(두 줄, 둘째 줄 앞에 달 모양이 붙는다).
- 계정(@yellowscarf.night) 설정: 노란 목도리 캐릭터, 음성 호흡 `"tight": true`, 문장 간격 `"gap"`, 끝 여백 `"tail"`.
- BGM: `"bgm": "night"` 이면 직접 만든 곡(`reels/sound.py`)을 깐다. `assets/music/` 에 파일이 있으면 그 파일을 쓰고
  출처는 `"music_credit"` 에 적는다. 목소리보다 7 LU 작게 **고정**하고 목소리가 나와도 줄이지 않는다. 출처는 캡션에 자동으로 들어간다.
- **전체 렌더 전에 반드시** `python -m reels preview output/<폴더>` 로 핵심 프레임을 뽑아 사용자에게 보여주고 승인받는다.
  이 명령은 겹침·발 미끄러짐·순간이동도 검사한다. 하나라도 있으면 build 가 멈춘다.
- 새 주제는 같은 부품(Walk, skeleton, draw_body, bubble, text)으로 새 장면을 만들고 `audit` 를 통과시킨다.
- 글꼴: `apt-get install -y fonts-nanum` (없으면 Noto Sans CJK 로 대체).

## 화면: Wan2.2 영상 위에 글자 얹기 (`film`)
오픈소스 영상 모델 Wan2.2(TI2V-5B, 3단계 증류판)를 이 컴퓨터의 CPU 로 돌린다. 유료 API 없음.
처음 한 번 `tools/wan/setup.sh` (모델 23GB). 설치 위치가 `~/wan` 이 아니면 `WAN_HOME` 을 지정한다. 이야기·타이밍은 `vanish` 와 같고 방과 캐릭터만 Wan 컷이다.
1. `tools/wan/guide.py` 로 구도 밑그림을 그린다. 제목(y<430)·자막(y 1330~1420)·알림 자리(오른쪽 위)를 비운다.
2. `prompts.json` 의 문장으로 **정지 컷(frames 1)** 을 먼저 뽑는다. 한 장 40초쯤. 시드를 바꿔 고른다.
3. **캐릭터 통일**: 기준은 창가에서 달을 보는 컷(`k1_moon`)의 얼굴이다. `tools/wan/puppet.py` 의 `Face` 로 모든 컷에 같은 얼굴을 얹는다.
   눈 너비는 머리의 9%, 눈 사이 30%, 홍조는 테두리 없이 은은하게. 몸까지 바꿀 때는 `sprite`/`paste` 로 옮기고 `mask` 로 경계만 다시 그린다.
4. 컷을 `film.dir/<id>.png` 에 두고 `heads`(머리 위치 [x, y, 반지름])를 적은 뒤 `python -m reels preview`. **승인받는다.**
5. 승인된 정지 컷을 `image` 와 `guide` 에 함께 넣고 `steps [900,757,522]` 로 영상을 만든다. 얼굴을 유지한 채 깜빡이고 고개를 돌린다.
6. `puppet.py clip jobs.json` 이 진해진 색을 정지 컷의 색으로 되돌리고, 매 장 눈을 추적해 기준 얼굴로 다시 그리고, 필요한 길이의 30fps 컷으로 바꾼다.
   Wan 은 움직이는 동안 눈을 키우거나 눈썹을 붙이므로 이 단계를 빼지 않는다. "sad", "tired" 같은 말은 눈썹을 부르니 쓰지 않는다.
   Wan 이 소품을 다른 물건으로 바꿔 그린 컷은 `"src": null` 로 두면 정지 컷을 직접 움직인다(파묻히며 눈 감기).
   576x1024 기준 2초에 15분쯤.
- 사라진 자리처럼 앞 컷과 이어지는 컷은 같은 배경에서 만들고, 정지 컷 그대로 쓴다.
- 글자는 Wan 에 맡기지 않는다(깨진다). 제목·알림·달력·자막은 전부 `reels/film.py` 가 얹는다.
- 평면 그림을 `image` 로 넣으면 색이 튀고 팔이 변한다. `image` 에는 Wan 이 만든 입체 정지 컷만 넣는다.
- 캐릭터 문구 "smooth white ball like a snowman" 을 유지한다. "bald", "humanoid" 를 쓰면 귀가 생긴다.

## 화면: 장소마다 다른 나 (`places`)
`film` 처럼 Wan 컷 위에 글자를 얹지만 이야기 틀이 다르다: 좌우 대비(훅) → 장소 1·2·3 → 세 칸 → 큰 문장 → 댓글 질문.
비트의 `act`: hook → friends → work → home → fake → sides → same. 컷 id: friends, desk, home, end (`places.dir`).
- 값: `title`, `heads`, `pals`(친구들 머리), `loud_small`/`loud`(말풍선 [글, 가운데 x, 윗변 y, 크기, 말한 사람]), `brief`(점점 짧아지는 3개), `final`(두 줄), `cta`(두 줄).
- 첫 프레임부터 제목·대비·자막이 다 떠 있다. 큰 문장 2초, 질문 3초를 못 채우면 검사가 막는다 → `tail` 을 늘린다.
- 여러 명이 나오는 컷은 Wan 에게 움직임을 맡기지 말고 `tools/wan/troupe.py` 로 정지 컷을 층으로 나눠 움직인다 (발 고정).
- 새 정지 컷은 `puppet.unify` 로 얼굴부터 기준 얼굴로 바꾼 뒤 움직임을 만든다. 입은 `mood`: smile / flat(담담).

## 화면: 여러 명이 나오는 이야기 (`family`)
기대는 가족(훅) → 1 달래기·먼저 알아채기 → 2 "괜찮아" → 3 철들었네 → 모두 물러남 → 큰 문장 + 댓글 질문.
비트의 `act`: hook → soothe → parents → fine → kid → turn → daughter. 컷 id: hook, soothe, parents, alone, kid, moon, tie.
- 여러 명 컷은 `tools/wan/family_shots.py` 가 `cast.py` 로 그린다. 빈 방은 Wan 정지 컷, 사람은 기준 그림에서 오린 몸(hero, blue, pink, sage, plum, sand).
- 순서: `reels preview` 로 비트 시각을 만들고 → `family_shots.py <plan.json> <그림 폴더> <shots 폴더> [컷] [조각/전체]` → 다시 `reels preview` 로 겹침 검사.
  음성이나 `gap` 을 바꾸면 컷을 다시 그린다. 몇 장만 볼 때는 맨 뒤에 `0.5,1.7` 처럼 초를 준다.
- 말풍선은 `family.say`: [컷, 말하는 사람, 글, act, 기준 단어, 늦출 초, 떠 있는 초, 가운데 x, 윗변 y, 크기].
- 새 이야기에서 여러 명이 필요하면 Wan 에 맡기지 말고 `cast.Cast.put` 으로 장면을 짠다. 옮겨 갈 때는 `hops` (떠서 이동, 미끄러짐 없음).

## 화면: 문을 사이에 둔 이야기 (`youngest`)
밝은 방과 어두운 복도(훅) → 1 혼자만 모르는 이야기 → 2 닫히는 문 → 3 빈 식탁 → 큰 문장 → 문이 열리고 댓글 질문.
비트의 `act`: hook → later → kid → table → grown → tell. 만드는 순서는 `family` 와 같고 그리는 도구만 `tools/wan/youngest_shots.py`.
- 여닫는 문은 `tools/wan/door.py` 의 `Door`(경첩, 두께, 원근)와 `spill`(문틈에서 새는 빛)로 그린다. 문 자리는 plan 의 `youngest.sets`: 문틀 [왼, 오], 안쪽 기둥 [왼, 오], 위, 바닥. 새 배경이면 눈금을 얹어 다시 잰다.
- `grown` 은 Wan 컷을 `puppet.py clip` 으로 바꾼 것. Wan 움직임이 작으면 `moves`(부분만 밀기)와 `glance`(시선)를 더한다. 발과 배경은 상자 밖에 두어 고정한다.
- 물음표·말풍선 뒤에 밝은 물건(스탠드, 문)이 오지 않게 배경을 옮기거나 그 높이만 어둡게 한다.

## 화면: 같은데 다른 둘 (`twins`)
좌우 대비(훅: 생각 풍선 / 쏟아지는 말) → 1 생각이 백 개까지 → 2 엉킨 선이 하트로 → 3 별자리 아래 둘 → 목도리 하나와 큰 문장 → 댓글 질문.
비트의 `act`: hook → may → june → both → scarf → you. 컷은 `tools/wan/twins_shots.py`, 풍선·선·별자리는 `reels/twins.py` 가 그린다.
- 음성 문장은 "오월", "유월"로 쓴다(숫자 기호는 검사가 막는다). 자막에는 5월, 6월로 나온다.
- 작은 생각 풍선은 `halo`(머리 둘레 고리), 말풍선은 `fan`(부챗살, 멀수록 커짐)으로 놓는다. 서로도 머리와도 닿지 않는지 `crowd` 가 검사한다.
- 대본의 개수와 화면의 개수를 맞춘다: `MANY`(100)와 다르면 검사가 막는다.
- 둘이 목도리를 나눠 두른 그림은 Wan 정지 컷 하나를 `nudge` 와 기준 얼굴로 움직인다. 앞 장면의 빈 벤치는 같은 그림에서 사람만 지운 것이라 자리가 이어진다.

## 화면: 답장을 미루는 밤 (`reply`)
쌓이는 메시지와 엎어 둔 휴대폰(훅) → 1 들었다 내려놓기, 빈 답장 칸 → 2 답장 하나 뒤에 설명이 줄줄이 → 3 메시지마다 시계, 달이 움직임 → 목도리에 얼굴 묻기와 큰 문장 → 댓글 질문.
비트의 `act`: hook → hold → explain → later → rest → ask. 컷은 `tools/wan/reply_shots.py`, 풍선과 시계는 `reels/reply.py` 가 그린다.
- 메시지는 앱 화면처럼 그리지 않는다. 풍선 안은 막대와 점뿐이고 모두 일곱 개(`PILE`), 답하지 않았으니 뒤 컷에서도 그대로 남는다.
- 휴대폰을 들고 내리는 동작은 두 손과 휴대폰을 한 상자로 묶어 `nudge` 로 민다. 팔이 따로 놀지 않는다.
- 얼굴 묻기(`rest`)는 목도리 색으로 앞뒤를 나눠 머리만 목도리 뒤로 내린다.
- 음성 타이밍이 바뀌면 `reels preview` → plan 의 `rings`, `cue` 를 새 시각으로 → 컷을 다시 그린다.

## 화면: 뒤늦게 말이 떠오르는 밤 (`late`)
웃고 떠드는 친구들 옆에서 굳은 주인공과 빈 말풍선(훅) → 1 혼자 남은 밤, 차오르는 말 → 2 입 앞에서 멈춘 말과 가슴의 얼음 → 3 머리 위 작은 화면에서 다시 도는 그 장면 → 목도리를 쥐고 고개 들기, 말이 빛이 됨 → 댓글 질문.
비트의 `act`: hook → alone → freeze → replay → rest → ask. 컷은 `tools/wan/late_shots.py`, 말풍선·얼음·작은 화면·빛은 `reels/late.py` 가 그린다.
- 첫 프레임의 주인공은 웃지 않는다. `Face` 의 기준 입은 살짝 웃는 입이라 `mood="none"` 으로 입을 빼고 `worry()` 로 처진 눈썹, 꾹 다문 입, 땀을 얹는다. `flat` 은 홍조 때문에 웃는 얼굴로 읽힌다.
- 찬 조명(`light`)을 주면 목도리가 올리브색이 된다. `Cast.put(..., dye=0.85)` 로 노란색을 지킨다.
- 작은 화면은 훅 컷을 그대로 다시 튼다(`crop` 만큼). 그래서 `replay` 를 보려면 `hook` 컷이 먼저 있어야 한다.
- 화면의 "3시간 뒤" 는 첫 문장의 "세 시간" 과 같은 수여야 한다.
- 얼어붙으면 떨림과 몸짓이 모두 멎는다. 친구는 계속 움직여서 혼자 멈춘 것이 보인다.
- 음성 타이밍이 바뀌면 `reels preview` → plan 의 `cue`(born, chill, froze, warm) 를 새 시각으로 → 컷을 다시 그린다.

## Muse 지시서로 만드는 날 (예약 실행)
`episodes/<slug>/script.md` 의 대본을 그대로 읽히고, 맨 아래 수정안을 우선한다. 지시서에 "첫 문장 교체 규칙"이 있으면 후보와 새 문장을 `skilltools.hookscore`(영어 직역 기준)로 재서 가장 높은 것을 쓰고 점수를 적는다. 승인 대신 키프레임을 직접 보고 고친다.
끝나면 `episodes/<slug>/` 에 output.mp4, cover.jpg, plan.json 을 넣고 status.json 을 `video_ready`, owner `muse` 로 바꾼다. 게시는 Muse 가 한다.

## 화면: Blender 3D 장면 (예전)
plan.json 에 `scene3d` 를 넣으면 `reels/scene3d.py`(Blender, Cycles CPU, 로컬)가 장면을 렌더하고
`reels/motion3d.py` 가 고정 제목·물건/유령 라벨·자막을 얹는다. 고정 카메라, 어두운 타일 벽, 반사 바닥,
흰 클레이 캐릭터. 비트마다 `act` 를 단다: hold → putback → item(item: 0~2) ×3 → ghosts → reach → letgo → loop.
- `scene3d.items`: 물건 3개 `{"kind": "book|shoe|diary", "ghost": "read|run|write", "label", "ghost_label"}`.
- 렌더 시간: 30초 영상 약 40분 (15fps 렌더, 30fps 출력). 타이밍(음성)이 바뀌면 프레임을 다시 렌더한다.
- 새 주제가 이 장면(물건/미련/되고 싶었던 나)에 안 맞으면, 같은 부품(Figure, 포즈, 물건)으로 새 장면 함수를 만든다.

## 화면: 2D 모션그래픽 장면 (예전)
plan.json 에 `scene` 을 넣으면 `reels/motion.py` 가 그린다. 고정 카메라, 어두운 타일 벽, 흰 클레이 캐릭터 둘의 대비,
상단 고정 제목 + 큰 진행 카운터, 캐릭터 위 노란 숫자 라벨, 하단 한 줄 자막. 배경은 움직이지 않는다.
- `title`: 훅을 압축한 고정 제목 (14자 안팎). `counter`: `"{n}일째"` 같은 형식. `days`: 비트별 카운터 숫자.
- `left` / `right`: 대비되는 두 사람의 라벨과 값. 대본의 대비(하는 사람 vs 미루는 사람)에 맞게 쓴다.
- 숫자는 화면 표현이다. 대본에 없는 성과 수치(예: "100일 만에 연봉 2배")를 지어내지 않는다.
`scene` 이 없으면 예전 b-roll + 자막 방식으로 렌더한다.
