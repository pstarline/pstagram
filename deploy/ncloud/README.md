# 네이버 클라우드 + Tailscale 로 폰에서 쓰기

astral 이 도는 서버에 채팅 서버를 하나 더 얹는다. 폴더, 사용자 번호, 서비스가 astral 과 따로이고
메모리는 200MB 로 제한된다. 웹 포트는 서버 안에만 열리므로 **네이버 클라우드 ACG 는 바꾸지 않는다.**
폰과 서버는 Tailscale 로만 연결된다. 명령은 폰의 Termius 에서 한 덩어리씩 붙여넣는다.

## 1. 여유 확인
```bash
free -m; df -h /; systemctl is-active astral-crypto-paper
```
`free` 의 available 이 200 이상, 디스크 Avail 이 1.2G 이상이어야 한다. 모자라면 설치 스크립트가 알아서 멈춘다.

## 2. 설치
```bash
cd /root && git clone --depth 1 -b claude/serene-clarke-y1y8fx https://github.com/pstarline/pstagram.git
cd /root/pstagram && sudo nohup deploy/ncloud/setup.sh > /root/group-setup.log 2>&1 &
```
몇 분 걸린다. 접속이 끊겨도 계속된다. 아래에서 `설치 완료` 가 보이면 다음으로 간다.
```bash
tail -n 5 /root/group-setup.log
```

## 3. API 키 넣기
```bash
sudo nano /etc/pstagram-group/group.env
```
`ANTHROPIC_API_KEY=` 와 `MODEL_API_KEY=` 뒤에 따옴표 없이 붙여넣는다 (저장 Ctrl+O, Enter, 나가기 Ctrl+X).
`GROUP_WEB_KEY` 는 자동으로 만들어진 접속 열쇠다. 5번에서 쓰니 복사해 둔다. 이 화면은 캡처해서 공유하지 않는다.
```bash
sudo systemctl enable --now pstagram-group
sleep 5; sudo journalctl -u pstagram-group -n 10 --no-pager
```
`이 컴퓨터:` 줄이 보이고 `!` 로 시작하는 줄이 없으면 정상이다. 여기 나온 주소는 컨테이너 안쪽 주소라 쓰지 않는다.

## 4. Tailscale 연결
폰에 Tailscale 앱을 설치하고 가입한다. 서버에서는:
```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up --hostname=chat --accept-dns=false
```
나온 주소를 폰에서 열어 **폰과 같은 계정으로** 로그인한다. `--accept-dns=false` 는 서버의 DNS 설정을
바꾸지 않아 astral 에 영향이 없게 한다. 이어서:
```bash
sudo tailscale serve --bg 8010
tailscale serve status
```
HTTPS 를 켜라는 주소가 나오면 열어서 켜고 첫 줄을 다시 실행한다. HTTPS 를 켜면 서버 이름(`chat`)과 tailnet 이름이
공개 인증서 기록에 남는다. 내용이 공개되거나 남이 접속할 수 있게 되는 것은 아니다.
**`tailscale funnel` 은 쓰지 않는다.** 그 명령은 채팅을 인터넷 전체에 공개한다.

Tailscale 관리 화면(https://login.tailscale.com/admin/machines)의 `chat` 메뉴에서 **Disable key expiry** 를 켠다.
안 켜면 몇 달 뒤 연결이 끊겨 서버에서 다시 로그인해야 한다.

## 5. 폰에서 열기
1. 폰의 Tailscale 을 켠다.
2. `serve status` 에 나온 `https://chat.<이름>.ts.net` 을 Safari 로 연다.
3. 공유 버튼에서 **홈 화면에 추가**를 누르고, 생긴 아이콘으로 연다.
4. 접속 열쇠를 한 번 입력한다. 그 뒤로는 기억한다.

## 운영
| 할 일 | 명령 |
|---|---|
| 업데이트 | `cd /root/pstagram && git pull && sudo nohup deploy/ncloud/setup.sh > /root/group-setup.log 2>&1 &` |
| 설정을 바꾼 뒤 적용 | `sudo systemctl restart pstagram-group` |
| 상태와 오류 | `sudo journalctl -u pstagram-group -n 30 --no-pager` |
| 끄기 | `sudo systemctl disable --now pstagram-group` |
| 폰 연결만 끊기 | `sudo tailscale serve reset` |

- 하루 한도는 `GROUP_DAILY_TURNS`(기본 100마디, 한국 시간 자정 초기화). 금액 한도는 아니므로 Anthropic 과 Meta 콘솔에서 월 한도도 건다.
- 열쇠가 샜으면 `GROUP_WEB_KEY` 를 16자 이상의 다른 값으로 바꾸고 다시 켠다. 폰에서 새 열쇠를 물어본다.
- 대화는 `/var/lib/pstagram-group` 에 있다. astral 의 백업에는 포함되지 않는다.
