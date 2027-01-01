# 노란목도리 캐릭터 기준

- `face_ref.png`: 모든 컷의 얼굴 기준(달 컷). `tools/wan/puppet.py` 의 `Face` 에 넣는다. `face_ref_blank.png` 는 얼굴을 지운 같은 컷.
- `stills/`: 2편에 쓴 정지 컷 (576x1024). 새 컷의 `image`/`guide` 밑그림으로 다시 쓴다.
- `motion_jobs.json`: 2편에서 실제로 쓴 Wan 움직임 작업. `clip_jobs.json`: 그 결과를 30fps 컷으로 바꾼 설정.
  경로는 파일 이름만 적었다. 쓸 때 전체 경로로 바꾼다.
- 3편: `stills/friends_blank.png`(얼굴 지운 친구들, `tools/wan/troupe.py` 입력), `stills/ch_desk.png`, `ch_home.png`, `ch_end.png`.
- 맏딸 편: 빈 방 `stills/od_fam.png`, `od_kid.png`, 얼굴 지운 `od_moon_blank.png`(`family_shots.py` 에 줄 때는 fam.png, kid.png, moon_blank.png 로), 움직임 원본 `od_alone.png`, `od_tie.png`.
- 막내 편: 거실 문 `stills/yb_hook.png`, 복도 문 `yb_door.png`, 빈 식탁 `yb_table.png` (`youngest_shots.py` 에 줄 때는 hook.png, door.png, table.png 로, fam.png 는 `od_fam.png`), 움직임 원본 `yb_tie.png`.
- 쌍둥이자리 편: 방 `stills/gm_room.png`, `gm_cool.png`, `gm_warm.png`, 빈 벤치 `gm_sky.png`, 얼굴 지운 둘 `gm_pair_blank.png` (`twins_shots.py` 에 줄 때는 `gm_` 를 뗀 이름으로).
- 답장 편: `stills/rd_hook_blank.png`, `rd_hold_blank.png`, `rd_down_blank.png`, `rd_end_blank.png` (얼굴 지운 것), 떼어 낸 휴대폰 `rd_phone_lit.png`, `rd_phone_back.png` (`reply_shots.py` 에 줄 때는 `rd_` 를 뗀 이름으로).
- 뒤늦은 말 편: `stills/lw_room.png` (왼쪽 등불, 오른쪽 찬빛 빈 방), `lw_night_blank.png`, `lw_bed_blank.png`, `lw_hold_blank.png` (얼굴 지운 것). `late_shots.py` 에 줄 때는 `lw_` 를 뗀 이름으로.
