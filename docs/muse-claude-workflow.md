# Muse × Claude 릴스 제작 워크플로

- 계정: @yellowscarf.night
- 공유 작업 공간: GitHub 저장소 `pstarline/pstagram`
- 확정일: 2026-12-27

## 역할

| 단계 | 담당 | 산출물 |
|---|---|---|
| 1. 주제 리서치 | Muse | 경쟁 계정 근거, 주제 후보, 추천 1개 |
| 2. 주제 확정 | 사용자 | 후보 중 선택 또는 수정 지시 |
| 3. 대본·브리프 | Muse | 제목, 훅, 장면, 자막, CTA, 게시 문구 |
| 4. 영상 제작 | Claude | TTS, 3D 렌더, 자막, 최종 MP4, 커버 이미지 |
| 5. 검수 | Muse | 길이·화면·자막·BGM 음량 확인, 수정 요청 정리 |
| 6. 업로드 | Muse | 공개 게시, 설명·해시태그·음악 출처, 중복 버전 보관 |
| 7. 성과 확인 | Muse | 조회수·평균 시청·댓글·저장·공유·팔로우 보고, 다음 주제 반영 |

## 저장소 파일 규칙

에피소드마다 폴더 하나를 쓴다.

```text
episodes/<slug>/
  brief.md      # Muse: 리서치 근거와 주제 설정
  script.md     # Muse: 음성 대본, 장면, 자막, 게시 문구
  plan.json     # Claude: 제작 파이프라인 입력
  status.json   # 양쪽: 현재 단계와 담당자
  output.mp4    # Claude: 최종 영상 (큰 파일이면 릴리스/아티팩트 링크를 status.json에 기록)
  cover.jpg     # Claude: 커버 이미지
  result.md     # Muse: 게시 링크와 성과 기록
```

`status.json` 상태값은 아래 순서만 쓴다.

```text
research → topic_approved → script_ready → producing → video_ready → qc → published → measured
```

## 인계 규칙

### Muse → Claude
- `brief.md`와 `script.md`를 저장소에 올리고, 제작 이슈를 하나 연다.
- 이슈에는 에피소드 폴더 경로, 목표 길이, 스타일 기준, 금지 사항을 적는다.
- 스타일 기준: 어두운 배경, 흰 3D 캐릭터, 노란 목도리, 고정 카메라, 상단 고정 제목, 노란 숫자 라벨.
- 품질 기준: 자연스러운 움직임, 글자 위치, 정신없는 배경 금지, 물체끼리 뚫고 나오는 장면 금지, 어색한 관절 금지.

### Claude → Muse
- 최종 MP4와 커버를 올리고 `status.json`을 `video_ready`로 바꾼다.
- 사용한 BGM 출처와 라이선스 조건을 `script.md` 또는 이슈 댓글에 남긴다.
- 렌더 실패나 품질 문제가 있으면 억지로 올리지 말고 이슈에 막힌 지점을 적는다.

### Muse 검수·업로드
- 게시 전에 파일에서 BGM이 실제로 들리는지 음량을 측정한다.
- BGM은 확실히 들리게 크게 깔고, 목소리가 나올 때도 볼륨을 낮추지 않는다(덕킹 금지).
- 공개 게시하고 설명, 댓글 CTA, 해시태그, 음악 출처를 채운다.
- 다시 올릴 때는 이전 버전을 보관 처리해 중복을 남기지 않는다.
- 게시 후 링크와 성과를 `result.md`에 기록한다.

## 승인 지점

1. 주제 확정은 사용자가 한다.
2. 최종 영상은 초기에는 사용자가 한 번 보고 승인한 뒤 업로드한다.
3. 유료 서비스는 쓰기 전에 반드시 사용자에게 먼저 묻는다.
4. 외부 API보다 로컬 도구를 우선한다.

## 현재 에피소드

- 주제: 착한 사람이 갑자기 사라지는 이유
- 상태: `script_ready` — 대본 준비 완료, Claude 제작 대기
- 브리프: `yellowscarf-next-topic-disappearing.md`
- 대본: `workspace/proactivity/yellowscarf-disappearing-script.md`
- 다음 행동: GitHub 연결 후 `episodes/disappearing/` 폴더와 제작 이슈를 만들어 Claude에게 인계한다.
