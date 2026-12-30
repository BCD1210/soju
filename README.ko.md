<p align="center"><img src="docs/assets/soju-logo.png" width="128" height="128" alt="Soju logo"></p>

# Soju (한국어)

> **Apple Silicon 맥에서 Windows 게임을 하는 무료 오픈소스 앱.**

Soju는 M1 이후 맥에 **Battle.net·Steam·Epic Games·GOG GALAXY·EA 앱·Rockstar Games Launcher·Ubisoft Connect·넥슨플러그(Nexon Plug)** 공식 Windows 런처를 설치하고, 런처마다 Wine 환경을 따로 두고, 게임을 맥 라이브러리 한 곳에 모아 보여줍니다. CrossOver 없이 Battle.net과 디아블로 2: 레저렉션을 돌리려고 시작한 프로젝트입니다.

![Soju 통합 게임 라이브러리](docs/assets/soju-library.png)

<table>
<tr>
<td width="50%"><a href="docs/assets/hogwarts-dlss-mac.mp4"><img src="docs/assets/hogwarts-dlss-mac.webp" alt="맥에서 MetalFX로 NVIDIA DLSS를 켠 호그와트 레거시"></a></td>
<td width="50%"><a href="docs/assets/d2r-first-person-mac.mp4"><img src="docs/assets/d2r-first-person-mac.webp" alt="맥에서 1인칭으로 하는 디아블로 2 레저렉션"></a></td>
</tr>
<tr>
<td><b>호그와트 레거시</b>(에픽), NVIDIA DLSS 켬. 애플 MetalFX가 2295×961을 3440×1440으로 키웁니다. M4 Pro, 약 35~40 FPS.</td>
<td><b>디아블로 2 레저렉션 1인칭</b>, 맥 화면에서 마우스로 시점, W A S D로 이동, DLSS 켬. M4 Pro, 1920×1080 창, 약 60~110 FPS.</td>
</tr>
</table>

**[Soju 1.14.76 맥 앱 받기](https://github.com/BCD1210/soju/releases/download/v1.14.76/Soju-1.14.76-macos-arm64.zip)**, 또는 터미널에서 설치:

```bash
brew install BCD1210/soju/soju
soju install
```

앱은 macOS 14 이상에서 돌아갑니다. 디아블로 2: 레저렉션은 macOS 26.4 이상, Steam 게임은 macOS 26 이상이 필요합니다.

[Soju가 해 주는 것](#soju가-해-주는-것) · [되는 것](#되는-것) · [설치 안내](#설치-한-줄) · [30초 게임 플레이 영상](https://didimlabs.com/#demo) · [맥에서 디아2 돌리기](https://didimlabs.com/guides/ko/diablo-2-mac.html) · [Discord](https://discord.gg/ttBDcF5ftz) · [English](README.md) · [简体中文](README.zh.md)

게임마다 호환성이 다르고, 커널 안티치트가 붙은 게임은 실행되지 않습니다. 게임과 스토어 클라이언트는 포함하지 않습니다. Apple GPTK 파일은 설치할 때 Soju가 받아 옵니다.

## Soju가 해 주는 것

**맥에서 NVIDIA DLSS.** DLSS를 지원하는 게임은 설정에 DLSS가 나오고, 확대는 애플 MetalFX가 합니다(Battle.net, Epic, GOG, EA, Rockstar, Ubisoft, Steam의 DirectX 12 모드, Xbox PC 게임. Soju가 설치하는 애플 GPTK 3.0 필요). M4 Pro, 3440×1440에서 잰 값: 디아블로 2 레저렉션 1인칭은 51~66 FPS에서 63~74 FPS로 올랐고, 호그와트 레거시는 AMD FSR 2 Quality와 같은 약 39 FPS였습니다(이 게임은 CPU가 한계).

**스토어가 달라도 라이브러리는 하나.** Battle.net, Steam, Epic, GOG, EA, Rockstar, Ubisoft, Xbox PC 게임이 표지와 함께 한 창에 모입니다. Play를 누르면 Soju가 맞는 런처를 엽니다.

**공식 런처, 내 계정 그대로.** 각 스토어의 Windows 클라이언트를 스토어가 배포하는 설치 파일로 깝니다. 로그인은 스토어 화면에서 직접 하고, 구매·다운로드·업데이트는 스토어가 처리합니다.

**스스로 점검하는 설치.** 설치할 때 쓸 스토어를 먼저 고르고, 거기에 필요한 것만 받습니다. 받는 파일은 모두 검증합니다(SHA-256, GPTK는 Apple 서명). 문제가 생기면 `soju doctor`가 무엇이 잘못됐는지 알려 줍니다.

**설정은 게임 화면에서.** 게임 상세 창에서 마지막 플레이 시각, FPS 표시, Steam 게임의 그래픽 방식을 바꿉니다. DXVK가 더 잘 맞는 게임은 자동으로 바꾸고 이유를 보여 줍니다.

**Steam 게임 소리.** WMA로 저장된 음성이 나오고, 5.1·7.1 소리는 맥 스테레오 스피커에 맞게 섞여 나옵니다. 둘 다 사용자가 Skyrim Special Edition에서 제보하고 확인했습니다. 컷신용 H.264 디코더도 함께 설치합니다.

**TV나 아이패드로 플레이.** 스트리밍을 켜고 다른 화면에 무료 Moonlight 앱을 깔면, 게임은 맥에서 돌고 화면만 넘어갑니다.

**무료, 그리고 내 맥 안에만.** 오픈 소스이고 Soju 계정이 필요 없습니다. 라이브러리, 로그인 정보, 로그는 맥에만 저장합니다. 앱은 서명·공증된 릴리스로 스스로 업데이트합니다.

## 되는 것

따로 적지 않은 줄은 M4 Pro / macOS 26.5에서 직접 확인했습니다. "사용자 제보"는 사용자가 확인한 결과입니다.

| 게임 | 스토어 | 상태 | 비고 |
| --- | --- | :-: | --- |
| Diablo II: Resurrected | Battle.net | ✅ 인게임, 온라인 | **macOS 26.4 이상** 필요, [가이드](https://didimlabs.com/guides/ko/diablo-2-mac.html) |
| 디아블로 4 | Battle.net | ✅ 인게임 (무료 체험판) | 캐릭터 생성, 첫 지역 진입까지 확인. 소리와 프레임은 미확인. 고해상도 에셋 제외 97GB. [가이드](https://didimlabs.com/guides/ko/diablo-4-mac.html) |
| Hogwarts Legacy | Epic | ✅ 인게임 | 시작할 때 뜨는 "AMD 드라이버" 경고는 무시해도 됩니다 |
| StarCraft: Remastered | Battle.net | ✅ 인게임 | 컴퓨터 상대 대전까지 확인, 멀티플레이는 미확인, [가이드](https://didimlabs.com/guides/ko/starcraft-mac.html) |
| Heroes of the Storm | Battle.net | ✅ 인게임 (사용자 제보) | M3 Ultra에서 1920×1200 울트라 60 FPS(수직동기), CX 엔진. 게임 중에 연결한 헤드폰도 소주 1.14.57(엔진 v1.11)부터 바로 잡힘. 1920×1200 해상도가 없는 화면에서 첫 실행 때 e_gfxErrorAPIError로 꺼지던 문제는 1.14.58에서 고침. 1.14.59부터 두 번째 실행부터는 화면 원래 해상도로 실행, [#246](https://github.com/BCD1210/soju/issues/246) |
| 디트로이트: 비컴 휴먼 (데모) | Steam | ✅ 인게임 | 맥 미니 M4 Pro, macOS 26.5. Steam 지원 v6의 MoltenVK로 Vulkan을 그립니다. 처음 실행할 때 셰이더 준비에 몇 분 걸립니다. "그래픽카드가 공식 지원되지 않는다" 경고는 OK를 누르면 됩니다 |
| 오버워치 2 | Steam | ✅ 메인 메뉴, 온라인 | Play를 누르면 Steam이 **DirectX 12 mode**로 알아서 바뀝니다(Stores > Steam, `soju steam-gptk on`). 처음 한 번 배틀넷 계정 연결을 묻습니다. [가이드](https://didimlabs.com/guides/ko/overwatch-2-mac.html) |
| The Elder Scrolls V: Skyrim Special Edition | Steam | ✅ 인게임 (사용자 제보) | M5 Pro, macOS 27.2, Soju 1.14.8. 대사와 서라운드 소리 확인 ([#95](https://github.com/BCD1210/soju/issues/95)) |
| Guilt Free (Unity Direct3D 11 게임) | Steam | ✅ 인게임, 창 모드 | [docs/STEAM-GAMES.md](docs/STEAM-GAMES.md) |
| The Witcher 3 (Remastered) | Steam | ✅ 게임 플레이 (사용자 제보) | M5 Pro, macOS 27.2, Soju 1.14.16: RT 울트라에서 60 FPS(수직 동기화) 유지, 소리 정상. Apple GPTK 4.0 beta 3 필요(1.14.10부터 설치됨). REDlauncher가 꺼져서 제보자는 CX 엔진에서 `witcher3.exe`를 직접 실행했고, Steam의 DirectX 12 모드로는 아직 해 보지 않았습니다 ([#112](https://github.com/BCD1210/soju/issues/112)) |
| Diablo II: Resurrected (Steam판) | Steam | 🟡 실행됨 (사용자 제보) | DirectX 12 mode에서. 디스코드에서 사용자가 잘 된다고 알려 줬습니다(2026-11-17). Steam판이 없어 저희가 직접 확인하지는 못했습니다 |
| Diablo IV (Steam판) | Steam | ✅ 게임 안 (사용자 제보) | M5 Pro 48GB, macOS 27.2.1: 1800×1169에서 약 60 FPS, 레이 트레이싱 작동, 복잡한 장면에서 조금 끊김. 약 5시간 플레이. 1.14.44부터 Play가 DirectX 12 모드를 알아서 켭니다 ([#186](https://github.com/BCD1210/soju/issues/186)) |
| Diablo II: Resurrected VR (오프라인) | Battle.net | 🧪 시뮬레이터만 확인 | `soju vr setup` 다음 `soju vr play`, [docs/VR.md](docs/VR.md) |

**안 되는 것:** 커널 안티치트(EAC, BattlEye, Vanguard)가 붙은 게임 전부.

| 런처 | 로그인 | 게임 설치 | 비고 |
| --- | :-: | :-: | --- |
| Battle.net | ✅ | ✅ | |
| Steam (Windows 클라이언트) | ✅ | ✅ | 별도 Wine 11 환경 사용 |
| Epic Games Launcher | ✅ | ✅ | 창을 닫으면 메뉴 막대에 남습니다 |
| GOG GALAXY | ✅ | ✅ | 로그인 후 라이브러리에서 설치·플레이 |
| Xbox PC / Microsoft Store | ✅ | ✅ | 실험 기능. Retro Classics가 플레이됩니다 |
| EA 앱, Rockstar Games Launcher, Ubisoft Connect | 로그인 창까지 | 아직 확인 못 함 | |
| 넥슨플러그 (Nexon Plug + NGM) | 로그인 창까지 | 웹 실행 연동 | Safari·Chrome의 `ngm://`, `ngmj://`, `nexonplug://` 게임 시작 링크 지원 |

다른 게임은 [게임별 상태](https://didimlabs.com/ko/mac/)와 [사용자 제보](docs/COMPATIBILITY.md)에 있습니다. 다른 게임을 돌렸거나 막힌 게임이 있으면 게임 상세 창의 **Report How It Ran**을 누르거나, [Discussions](https://github.com/BCD1210/soju/discussions)에 올리거나, [Discord](https://discord.gg/ttBDcF5ftz)에서 물어봐 주세요.

## 설치 (한 줄)

```bash
curl -fsSL https://didimlabs.com/install.sh | bash
```

Homebrew로도 됩니다:

```bash
brew install BCD1210/soju/soju
soju install     # 이후: soju battlenet / soju d2r / soju steam / soju epic / soju gog / soju ea / soju rockstar / soju ubisoft
```

설치기는 **다운로드 전에 원하는 런처부터 선택**합니다. Steam만 선택하면 CX 엔진과 애플 GPTK를 받지 않습니다. Steam 그래픽 구성요소는 SHA-256으로 검증한 뒤 Soju 전용 Wine 11.0 환경에 자동으로 설치합니다. Battle.net·Epic·GOG는 공통 CX 엔진과 사용자가 별도로 받은 애플 GPTK를 사용합니다. 각 런처의 보틀·로그인·게임은 독립적으로 유지합니다.

[Soju 맥 앱 다운로드](https://github.com/BCD1210/soju/releases/download/v1.14.76/Soju-1.14.76-macos-arm64.zip): 네이티브 앱 프리뷰에서 설치된 게임과 보유 게임, 스토어 검색, 즐겨찾기, 게임 실행, 플랫폼 관리를 한 화면에서 다룰 수 있습니다. [설치 안내와 요구 사항](docs/DESKTOP.md)을 확인해 주세요.

## 일상 명령

```bash
soju doctor      # 스택 전체 점검, 뭐가 문제인지 출력 (이슈 올릴 때 이 출력을 붙여주세요)
soju update      # 스크립트와 엔진 업데이트 (GPTK와 보틀은 그대로 둠)
soju uninstall   # 앱·보틀·엔진 제거, 항목마다 확인 후 진행
soju fps on      # 게임 화면 구석에 프레임(FPS)·프레임 시간 표시 (애플 Metal HUD), soju fps off로 끔
```

- **게임에서 FPS 보기:** Platforms의 체크박스나 `soju fps on`. 그다음 실행한 게임에 애플 Metal HUD(프레임, 프레임 시간, GPU)가 뜹니다. 호환성 보고할 때 숫자를 적기 좋습니다.
- **게임별 알려진 설정:** 기본값인 DXMT보다 DXVK에서 더 잘 도는 것으로 알려진 스팀 게임(스카이림 SE, 다크소울 3 등, [resources/steam-profiles.json](resources/steam-profiles.json))은 스팀을 켤 때 한 번 DXVK로 바꿉니다. 직접 바꾼 설정이 우선이고, `soju steam-games renderer reset <game.exe>`로 되돌리면 다시 적용하지 않습니다.
- **Battle.net 게임을 외장 드라이브에:** 라이브러리에서 설치된 게임을 열고 **Move to Another Drive…** 를 누르거나 `soju storage move battlenet:fenris "/Volumes/T7"`. 게임을 복사하고 원본과 비교한 다음 맥의 공간을 비웁니다. **Move Back to This Mac** 으로 되돌립니다. 새 게임을 처음부터 외장 드라이브에 설치하려면 `soju storage place battlenet "Diablo IV" "/Volumes/T7"` 을 먼저 실행하고 Battle.net에서는 기본 위치 그대로 설치합니다. 다른 Wine 앱이나 백업에 이미 있는 게임 폴더는 복사 없이 그대로 씁니다: **Accounts → Use Existing Battle.net Game…** (또는 `soju storage import battlenet <폴더>`) 후 Battle.net에서 Install 또는 Locate. APFS, Mac OS 확장, exFAT 드라이브를 지원합니다. 세이브와 런처는 맥에 남고, 드라이브를 뽑은 게임은 라이브러리에 남아 연결하라고 알려 줍니다.

## 앱에 더 있는 것

- **보유 게임 가져오기:** Steam 공식 로그인으로 보유 게임을 가져오고(API 키 불필요), GOG GALAXY가 저장해 둔 보유 목록도 가져옵니다. 설치된 게임과 설치 안 된 게임이 한 라이브러리에 같이 보입니다. Epic·Battle.net 보유 목록 연동은 아직 없습니다. [설정 안내](docs/ACCOUNTS.md)
- **Discover:** Steam·GOG·Microsoft Store의 상품과 가격을 검색하고 공식 스토어로 연결합니다.
- **Platforms:** 런처 설치, 구성요소 업데이트, 진단을 한 화면에서 합니다. CLI와 런처별 바로가기도 그대로 쓸 수 있습니다.
- **Xbox PC (실험 기능), TV·아이패드 스트리밍, Didim Labs Store:** 아래 [TV·아이패드](#tv아이패드), [Didim Labs Store](#didim-labs-store)와 [Xbox PC](#xbox-pc--microsoft-store-xodus-백엔드-실험-기능) 항목에 있습니다.

기본 Wine 엔진은 CodeWeavers 공개 소스로 빌드하고, Steam은 별도의 Wine 11 환경을 씁니다.

## 핵심 발견 3가지

설치와 실행을 안정화하면서 확인한 원인과 해결 방법:

1. **`ROSETTA_ADVERTISE_AVX=1`**: D2R 로더는 AVX 명령어가 필수입니다. 이 환경변수가 없으면 게임이 그래픽 초기화 전에 86MB/0%CPU로 영원히 멈춥니다. "맥에서 D2R이 실행 안 됨"의 정체입니다.
2. **D3DMetal 페이로드 레이아웃**: 애플 GPTK 페이로드는 세 부분이고 셋이 다 있어야 D3DMetal이 붙습니다. `lib/external/`(libd3dshared + D3DMetal.framework), Wine 자체 DLL을 대체하는 애플의 PE shim `d3d11.dll`·`d3d12.dll`·`dxgi.dll`(+ `atidxx64`, `nvapi64`, `nvngx`)을 `lib/wine/x86_64-windows/`에, 그리고 shim마다 `lib/wine/x86_64-unix/<shim>.so`를 `lib/external/`로 가는 **심링크**로. 실물을 복사하면 `@loader_path`가 어긋나 assertion 루프로 죽고, Wine 자체 `d3d11.dll`을 그대로 두면 D3D가 wined3d로 돌아가며 Epic Games Launcher는 시작 직후 크래시합니다. `soju gptk`가 세 부분을 모두 설치합니다.
3. **Battle.net Agent 서명검증 수정**: Agent는 접속한 클라이언트의 서명을 자기 작업폴더(버전 하위폴더) 기준 상대 파일명으로 검사합니다. 서명된 `Battle.net.exe` 사본을 각 `Battle.net.NNNNN` 폴더에 넣으면 통과합니다 (에러 `BLZBNTBNA00000005` 해결).

함정 하나: 실행 체인에 애플 보호 바이너리(`nohup`, `arch` 등)를 두면 macOS가 `DYLD_*` 변수를 제거해 라이브러리를 못 찾습니다.

**가이드:** [맥에서 디아2 돌리기](https://didimlabs.com/guides/ko/diablo-2-mac.html) · [맥에서 스타크래프트 리마스터 하기](https://didimlabs.com/guides/ko/starcraft-mac.html) · [영문 가이드 모음](https://didimlabs.com/)

## 직접 빌드하고 싶다면: CrossOver 불필요

애플 Game Porting Toolkit 파일은 4단계에서 받아 옵니다. 직접 받은 파일을 쓰려면 무료 Apple ID로 애플에서 dmg를 받아 먼저 마운트해 두면 됩니다.

```bash
# 1. 스크립트 받기
git clone https://github.com/BCD1210/soju.git && cd soju

# 2. 런타임 구성요소 확보 (x86_64 dylib + wine-mono, 전부 무료 오픈소스 릴리스에서)
scripts/get-components.sh

# 3. GPL 소스에서 엔진 빌드 (30~60분)
scripts/build-engine.sh

# 4. 애플 GPTK 설치 (애플 파일을 받아 애플 서명을 확인한 뒤 설치)
scripts/fetch-gptk.py
#    (애플의 "evaluation environment for Windows games" dmg를 마운트하고
#    scripts/get-gptk.sh를 실행해도 됩니다. CrossOver가 있으면 거기서 추출합니다)

# 5. 보틀 생성 + Battle.net 설치 (블리자드 공식 설치기, 완전 자동)
scripts/create-bottle.sh

# 6. 플레이
scripts/play.sh battlenet   # 런처 → 로그인 → 게임 설치·플레이 (창을 닫으면 Windows처럼 종료. 설정에서 "트레이로 최소화"로 바꾸면 독 아이콘 클릭으로 복귀)
scripts/play.sh d2r         # 게임 직접 실행 (오프라인)
scripts/play.sh kill        # 전부 종료
```

이미 CrossOver 보틀에 게임이 설치돼 있다면 `scripts/setup-bottle.sh`로 복제하세요 (28GB 재다운로드 회피).

## Epic Games Launcher

같은 엔진, 별도 보틀, 추가 트릭 없음: Epic의 CEF는 이 빌드에서 GPU 프로세스가 죽지 않아 런처가 기본 커맨드라인 그대로 뜹니다. 검증 2026-08-29: 공식 MSI 무인 설치(~30초), 런처 UI, 로그인.

```bash
scripts/create-epic-bottle.sh    # 공식 Epic MSI, 무인 설치
scripts/play.sh epic             # 로그인 → 게임 설치·플레이
scripts/play.sh epic-kill        # Epic 보틀 종료 (창을 닫으면 런처는 메뉴바 트레이로 들어감. 독 아이콘 클릭, 또는 메뉴바 아이콘 더블클릭/우클릭으로 복귀)
```

검증 2026-08-30: 런처에서 Hogwarts Legacy 71GB 설치 후 인게임까지(UE4, D3DMetal 경유 D3D12). 알아두실 점 두 가지: 한글/일본어/중국어 입력기는 이제 상관없습니다(engine-v1.5부터 Windows처럼 입력기 밑의 영문 레이아웃으로 키 테이블을 만들어서, 게임 중 한글로 바꿨다 돌아와도 됩니다). 게임이 전체화면으로 뜨면 게임 자체 디스플레이 설정에서 창 모드로 바꾸면 됩니다(Soju가 강제하지 않습니다). wine 11.0의 알려진 문제 하나: 여러 Wine 창(런처, 게임, 다른 보틀)을 오간 뒤 게임이 키보드 입력을 못 받는 경우가 있으며 재시작해야 풀립니다. upstream은 wine 11.11에서 수정했습니다.

### EA 앱, Rockstar Games Launcher, Ubisoft Connect, 넥슨플러그(Nexon Plug)

```bash
soju ea-install        # 또는 rockstar-install / ubisoft-install / nexon-install: 별도 보틀, 공식 설치 파일
soju ea                # 또는 rockstar / ubisoft / nexon: 로그인, 게임 설치, 실행
soju ea-kill           # 또는 rockstar-kill / ubisoft-kill / nexon-kill
```

검증 2026-11-10(넥슨플러그 2026-12-29): 설치와 로그인 창까지(계정 로그인과 실제 게임 경기는 아직 테스트 안 함). 이 런처들의 창은 Chromium 브라우저이고, GPU 프로세스가 다른 프로세스의 창에 그림을 그립니다. Wine의 맥 드라이버는 이걸 화면에 못 내보내서 CX 엔진에서는 창이 하얗거나 까맣게 나옵니다. 그래서 맥에서 CX 엔진을 복제(APFS 복제라 디스크를 더 쓰지 않음)한 두 번째 엔진에서 돌립니다. 여기에 launcher-support 구성요소, 즉 GPU 프로세스가 그린 화면을 다른 프로세스의 브라우저 창에 보여 주는 소주 패치 `patches/engine/0007-remote-child-layers.patch`를 넣은 맥 드라이버와 Direct3D 10/11용 DXMT를 얹습니다. Battle.net·Epic·GOG는 CX 엔진을 그대로 씁니다. EA 앱은 처음 켤 때 스스로 업데이트한 뒤 로그인 화면을 엽니다. 넥슨플러그 보틀에는 넥슨 게임 매니저(`NGM.exe` / `NGM64.exe`)와 넥슨 한글 폰트·한국어 로캘이 함께 설치되며, `Soju.app`이 `ngm://`, `ngmj://`, `nexonplug://` 주소를 받아 Safari나 Chrome에서 넥슨 웹사이트의 게임 시작 버튼을 누르면 맥용 `nexonplug://` 링크를 Windows용 `NGM64.exe` 실행 인자로 변환해 바로 전달합니다(단, BlackCipher/NGS 등 커널 안티치트를 요구하는 게임은 온라인 대인 경기가 제한될 수 있습니다).

### GOG GALAXY

```bash
scripts/create-gog-bottle.sh      # 별도 보틀, 공식 웹 설치기(무인)
scripts/play.sh gog               # 로그인 → 게임 설치·플레이
scripts/play.sh gog-kill          # GOG 보틀 종료 (창을 닫으면 메뉴바 트레이로 들어가고, 독 아이콘 클릭으로 돌아옴)
```

검증 2026-08-30: 설치, 로그인, 라이브러리. GOG GALAXY 2.x는 CEF가 아니라 Qt6 + QtWebEngine이며, 이 엔진에서는 Qt의 D3D11 합성이 D3DMetal DXGI에 없는 `IDXGIResource`를 요구해 창이 검게 나옵니다. 해법은 Chromium을 CPU로 돌리는 것(`--disable-gpu`)인데, GOG가 `QTWEBENGINE_CHROMIUM_FLAGS`를 스스로 덮어쓰고 자기 커맨드라인도 무시하며 실행 파일 체크섬까지 검사해서 엔진 밖에서는 스위치를 넣을 방법이 없습니다. 그래서 엔진에 작은 훅(`patches/chromium-flags-append.patch`)을 넣었습니다: 프로그램이 `QTWEBENGINE_CHROMIUM_FLAGS`를 설정할 때마다 `SOJU_CHROMIUM_FLAGS`의 내용이 덧붙습니다. `play.sh gog`가 이 값을 설정합니다. 같은 패치에 `WINE_CUSTOM_FRAME`도 추가해, GOG 자체 타이틀바 위에 macOS 타이틀바가 겹치지 않게 했습니다. 자세한 내용은 [docs/DIAGNOSIS.md](docs/DIAGNOSIS.md).


게임은 아직 폭넓게 테스트하지 않았습니다. 커널 안티치트(EAC/BattlEye)가 필요한 게임은 Wine에서 돌지 않습니다.

## TV·아이패드

소주에서 스트리밍을 켜고, TV·아이패드·휴대폰에 무료 Moonlight 앱을 받아 화면에 나온 PIN을 소주에 넣으면, 맥에서 도는 게임을 그 화면에서 할 수 있습니다.

## Didim Labs Store

저희가 만든 맥 게임을 파는 탭입니다. 구매 버튼을 누르고 Polar에서 결제하면, 소주가 게임을 받아 SHA-256과 서명을 확인한 뒤 알아서 설치합니다. Wine 없이 돌아갑니다. 키는 키체인에 저장돼서 다시 설치할 때 또 묻지 않습니다. zip 파일이 이미 있으면 Library → Add Didim Labs game이나 `soju didim install <zip>`으로 설치하면 됩니다. 세이브는 `~/Library/Application Support`에 남습니다.

## Xbox PC / Microsoft Store (Xodus 백엔드, 실험 기능)

Microsoft 계정으로 로그인해 보유 게임과 PC Game Pass 게임을 가져오고, Microsoft Store를 검색하고, 게임을 내려받고 실행할 수 있습니다. **게임 실행은 실험 기능입니다.** M4 Pro·macOS 26.5에서 Retro Classics가 플레이되는 것을 확인했고, 다른 게임은 아직 확인하지 않았습니다. 게임별 Wine 설정은 `resources/xbox-compat.json`에 있습니다. 실행 방식은 맥에서 여러 게임이 실행된 MACxus와 같습니다. 실행하려면 CX 엔진과 Apple GPTK가 필요합니다. Xbox PC를 설정하면 엔진이 설치되고, GPTK는 Battle.net·Epic·GOG처럼 Platforms에서 추가합니다.

실행 방식: `xodus-cli run`이 라이선스를 받아 게임을 임시 RAM 디스크에 풀고, `scripts/xbox-wine.sh`가 전용 보틀(`xbox-bottle`)에서 CX 엔진과 D3DMetal로 실행합니다. 이 보틀에는 Xbox 게임 런타임 DLL(xgameruntime 등, LGPL, `resources/xbox-runtime.json`에 고정, 처음 한 번 약 600MB)과 Microsoft VC++ 런타임이 들어갑니다. 게임 중에는 `xodus-service`가 로그인·라이선스·클라우드 저장을 맡고, 게임이 쓴 파일은 끝날 때 게임 폴더로 복사됩니다. Library의 **Stop**으로 게임을 닫으면 저장 파일을 먼저 복사합니다.

백엔드는 [Xodus](https://github.com/xodus-gaming/xodus)(GPL-3.0)입니다. macOS용 배포본이 없어서 `soju xbox-install`이 맥에서 직접 빌드합니다. 고정 커밋의 Xodus 소스에 [MACxus](https://github.com/fladnaG86/MACxus)(MIT)의 패치 44개를 적용합니다. 패치와 `Cargo.lock`은 모두 SHA-256으로 검사하고, rustup의 Rust 1.99로 빌드합니다. 첫 빌드는 몇 분 걸리고 임시 디스크가 1.5GB쯤 필요합니다. 고정값은 `resources/xodus-backend.json`에 있습니다.

```bash
soju xbox-install            # 백엔드 빌드 (rustup·protobuf가 없으면 Homebrew로 설치)
soju xbox-login              # Microsoft 공식 로그인 창
soju xbox-sync KR            # 보유·Game Pass 게임 가져오기 (US, KR, GB, DE, JP)
soju xbox-download 9N116V0599HB   # Store 상품 ID로 다운로드, 다시 실행하면 이어받기
soju xbox-logout             # 로그아웃 (받은 게임은 유지)
```

- 다운로드 위치는 `~/.battlenet-macos/xbox-bottle/drive_c/XboxGames/<상품ID>`이고, 중단된 곳부터 이어받습니다.
- MSIXVC 형식의 GDK 게임만 받을 수 있습니다. MSIXVC2 게임은 *Not supported*로 표시됩니다 ([xodus#53](https://github.com/xodus-gaming/xodus/issues/53)).
- 로그인 정보는 macOS 키체인의 "Xodus Service" 항목에 저장됩니다. Soju는 게임 ID, 제목, 패키지 형식, 표지 이미지, 계정 표시용 Xbox 게이머태그만 저장하고 계정 이메일과 토큰은 저장하지 않습니다.
- 게임 실행용 Xbox 런타임 파일(xgameruntime 등, 약 600MB)과 Microsoft VC++ 런타임은 처음 한 번 받아서 체크섬을 확인합니다. MACxus가 일부 게임에 쓰는 PlayFab 저장 어댑터는 아직 없어서 그런 게임의 클라우드 저장은 동기화되지 않을 수 있습니다. Easy Anti-Cheat 게임은 맥에서 온라인 플레이가 안 됩니다.

## Steam 지원 (Steam판 D2R 포함)

**Steam GPTK 모드** (`soju steam-gptk on`, 또는 Stores > Steam > DirectX 12 mode. Steam 페이지가 DirectX 12를 요구하는 게임은 Play가 알아서 켭니다): Steam과 Steam 게임이 배틀넷과 같은 엔진·애플 GPTK에서 돌고, Steam 브라우저 창을 그릴 수 있는 Mac 드라이버를 씁니다. D3D12 게임과 Steam에서 파는 블리자드 게임(오버워치 2는 온라인 메인 메뉴까지 확인, D2R은 GPTK의 `libd3dshared`가 필요)에 씁니다. 기존 Steam 보틀을 복제한 별도 보틀을 써서 용량이 늘지 않고 설치한 게임도 그대로 보이며, 거기서 Steam 로그인을 한 번 합니다. `soju steam-gptk off`로 Wine 11 + DXMT로 돌아가면 기존 로그인이 그대로 있습니다.

**WMA 음성**(스카이림 SE 대사 등)은 Wine이 GStreamer로 디코딩합니다. Steam을 설치할 때와 `soju update` 때 소주가 gstreamer.freedesktop.org의 공식 macOS 패키지(SHA-256 고정, 처음 한 번 약 150MB)를 받아 Wine이 쓰는 오디오 플러그인과 라이브러리 42MB(음성·동영상 부품)만 `~/.battlenet-macos/gstreamer`에 남깁니다. 소주로 실행한 Steam이 이를 씁니다. Wine 11 Steam에 해당하며, Apple GPTK 엔진은 아직 GStreamer를 지원하지 않습니다.

**스테레오 스피커에서 5.1·7.1 소리.** 5.1이나 7.1 채널로 소리를 내는 게임(Skyrim Special Edition 등)은 맥 스피커에서 가운데와 뒤 채널, 곧 대사 대부분이 들리지 않았습니다. Steam 부품은 소주 패치를 넣은 Wine 오디오 드라이버를 함께 깔아, 이런 소리를 스테레오로 접어 스피커로 보냅니다. 가운데는 양쪽으로, 뒤와 옆 채널은 각자 쪽으로 갑니다 (#93).

D2R은 2026년 2월 Steam에도 *Infernal Edition*으로 출시됐습니다. Steam은 **다른 무료 엔진**을 씁니다: 최신 Steam 클라이언트의 CEF UI는 CrossOver 소스 계열 빌드에서 렌더링되지 않지만(검은 창, 크로스 프로세스 스왑체인 + CEF 샌드박스 문제), 고정된 upstream Wine 11 빌드 + `steamwebhelper` 래퍼(`--disable-gpu --single-process` 강제)로는 동작합니다. 이 해법은 [notpop/steam-on-m1-wine](https://github.com/notpop/steam-on-m1-wine)(MIT, 래퍼 소스는 `third_party/`에 동봉)에서 왔습니다. Steam은 별도 보틀이라 두 스택이 서로 간섭하지 않습니다:

```bash
scripts/create-steam-bottle.sh   # 전용 Wine 11 + 래퍼 + Valve 공식 설치기
scripts/play.sh steam            # 로그인 → 게임 설치·플레이
scripts/play.sh steam-kill       # Steam 보틀 종료
```

검증: M4 Pro / macOS 26.5. 로그인·라이브러리·실제 D3D11(Unity) 게임 인게임 렌더링까지 (DXMT 포크). 전체 배선은 `docs/STEAM-GAMES.md` + `scripts/setup-steam-games.sh` 참고. 참고: Steam 입력 시 macOS 입력기를 영어(ABC)로 전환하세요 (한글 IME 조합이 `?`로 보입니다).

**전제조건**: Apple Silicon 맥, Rosetta 2, Xcode CLT, Homebrew, 본인 배틀넷 계정. **Diablo II: Resurrected는 macOS 26.4 이상이 필요합니다**: 2026년 1월 블리자드가 넣은 안티치트가 Rosetta 2 버그를 건드리는데 Apple이 26.4에서 고쳤습니다. macOS 15에서는 게임이 실행 직후 죽고(배틀넷은 "업데이트"를 띄운 뒤 Initializing에 멈춤) CrossOver도 마찬가지입니다. 런처와 다른 게임은 이 버그와 무관하지만, 검증은 전부 macOS 26.5에서만 했습니다.

### GPTK가 왜 필요한가?

GPTK 안의 `libd3dshared.dylib`는 그래픽만이 아닙니다. **D2R 로더(안티치트)가 Rosetta 2를 통과하려면 이 파일의 '비네이티브 코드영역 등록' 기능이 필수**입니다. 없으면 AVX를 켜도 실행 직후 멈춥니다. 그래픽 자체는 D3DMetal 없이 순수 오픈소스 vkd3d/MoltenVK로도 돌아갑니다.

### 문제 해결

- **"Wine Mono Installer" 팝업** → 2단계가 생략된 것입니다. `get-components.sh` 후 `build-engine.sh`를 다시 실행하세요.
- **게임이 86MB/0% CPU로 영원히 멈춤** → AVX 변수 또는 libd3dshared가 게임에 전달되지 않은 것입니다. 반드시 `play.sh`로 실행하고 4단계를 확인하세요.
- **라이브러리 로드 실패(gnutls/freetype)** → `nohup`/`arch` 등 애플 서명 바이너리를 거치면 `DYLD_*`가 제거됩니다. `play.sh`로 실행하세요.
- **배틀넷 로그인 화면이 가끔 깜빡임(~1분 1회)** → 알려진 외관 이슈이며 자동으로 복구됩니다.
- **언리얼 엔진 게임 시작 시 "AMD graphics driver has known issues" 경고**(Hogwarts Legacy 등): D3DMetal이 자신을 구형 드라이버의 AMD 카드로 소개해 UE4의 드라이버 검사가 걸리는 것입니다. 무해하며 OK로 넘어가면 됩니다. 없애려면 게임의 사용자 `Engine.ini`(`AppData/Local/<게임>/Saved/Config/WindowsNoEditor/`)에 `[SystemSettings]` / `r.WarnOfBadDrivers=0`을 추가하세요.
- **GOG GALAXY: 알림 토스트가 뜨는 동안 오른쪽 아래가 검은 사각형으로 가려짐**, 토스트가 사라지면 함께 사라짐. 토스트는 GOG 알림 렌더러의 투명 레이어 창인데 Wine에는 DWM 합성이 없어 투명 영역이 검게 칠해집니다. 무해하며, GOG 설정에서 데스크톱 알림을 끄면 안 뜹니다.
- **이동키가 눌린 채로 고정되거나, 마우스는 되는데 키보드가 죽는 경우** (Hogwarts Legacy에서 확인): 키를 누른 사이에 키보드 포커스가 다른 Wine 창으로 넘어간 것입니다. 주범은 Epic(EOS) 오버레이라 `soju epic`은 이제 오버레이를 끕니다(`SOJU_EPIC_OVERLAY=1`로 복구, 적용하려면 `soju epic-kill` 후 재실행). v1.5 이전 엔진에서는 한글/일본어/중국어 입력기가 두 번째 원인입니다: 글자키가 자모나 가나로 번역돼 언리얼 게임이 버리고(ESC·방향키·F키만 됨), 전환 순간 누르고 있던 키는 고정됩니다. 그 엔진에서는 입력기를 영어(ABC)로 두거나 엔진을 업데이트하세요(`soju update`). 그래도 재발하면 `SOJU_KEYLOG=1 soju epic`이 `~/.battlenet-macos/logs/`에 키·포커스 로그를 남기니 이슈에 첨부해 주세요.
- **Epic: "your account has too many active logins"**, 모든 기기에서 로그아웃하거나 비밀번호를 재설정해도 그대로인 경우. 서버가 실제로 답하는 것은 `too_many_sessions`(18048)이고, 이는 보유 중인 세션이 아니라 *발급된* 세션 수에 대한 제한이라 재시도할수록 나빠집니다. 예전 엔진에서는 런처의 기기 키를 wine이 저장하지 못해 몇 번만 실행해도 걸렸습니다(`patches/ncrypt-persisted-keys.patch` 참고). 보틀을 끄고(`soju epic-kill`) 몇 시간 두어 카운터가 비워진 뒤 한 번만 실행하세요.

- **게임 종료 후(또는 실행이 죽은 뒤) 배틀넷이 "업데이트"(초기화 중)에 멈추고 플레이 버튼이 사라짐**: 게임 프로세스가 끝날 때마다 런처가 설치를 다시 점검합니다. 업데이트를 일시정지했다가 재개하면 플레이 버튼이 돌아오고 정상 실행됩니다. 설치 후 첫 플레이가 1분 안에 죽으면 플레이를 한 번 더 누르세요: 한 번 보고된 사례에서 두 번째 실행은 정상이었습니다. 일시정지 버튼이 아예 반응하지 않으면 클라이언트 자체가 멈춘 것입니다(일주일 넘게 켜 둔 뒤 Battle.net.exe가 CPU를 다 쓰며 돌던 사례): 독에서 배틀넷을 종료하고 다시 열면 플레이 버튼이 돌아옵니다.
- **플레이스테이션 패드(듀얼쇼크 4, 듀얼센스)를 페어링해서 macOS는 인식하는데 게임이 무시함** (블루투스 듀얼쇼크 4 + D2R, #42): `soju controllers`를 열면 DirectInput에만 보이고 XInput 슬롯은 전부 비어 있습니다. Wine은 소니 패드를 기본으로 raw HID 백엔드로 붙이는데, macOS에서는 그 백엔드가 패드를 XInput으로 내놓지 않고, 블리자드 게임은 XInput만 봅니다. 이제 `soju battlenet`이 소니 패드만 SDL 경로로 돌립니다(제조사 단위 레지스트리 항목이라 raw HID가 필요한 휠·스틱은 그대로). 그러면 Xbox 패드처럼 동작합니다. 이 설정은 보틀이 뜰 때 한 번 읽으므로, 배틀넷이 이미 켜져 있었다면 `soju kill`로 완전히 내렸다가(창만 닫으면 보틀이 한동안 살아 있을 수 있습니다) 다시 여세요. `soju controllers`의 "Disable hidraw"를 켜면 모든 장치에 같은 효과입니다. 소니 패드에 raw HID를 되돌리려면 `HKLM\System\CurrentControlSet\Services\WineBus\Devices\054C`의 `Hidraw`를 1로 두면 됩니다.
- **Steam 로그인 창이 끝내 뜨지 않음** (`steam.exe`와 `steamwebhelper`가 CPU 0%로 멈춰 있고, `dumps/`에 `BMainLoop appears to have stalled`가 담긴 `assert_steam.exe_*.dmp`가 생김, #55): Steam용 Wine 11.0은 Steam 메인 루프에서 Mac의 모든 오디오 장치를 포맷 하나씩 확인하는데, 일부 Mac에서는 이 과정이 Steam이 허용하는 시간보다 오래 걸립니다. 이제 `soju steam`은 Steam 클라이언트 프로세스만 Core Audio에 접근하지 않게 해서 다음 실행부터 해결됩니다(멈춰 있다면 먼저 `soju steam-kill`). 게임과 상점 영상 소리는 그대로이고, 음성 채팅 같은 클라이언트 자체 오디오만 꺼집니다. 다시 켜려면 Steam 보틀의 `HKCU\Software\Wine\AppDefaults\steam.exe\DllOverrides`에서 `winecoreaudio.drv`를 `builtin`으로 바꾸세요.
- **BLZBNTBNA00000005** → `play.sh`가 서명된 exe를 자동으로 넣어 줍니다.

## 라이선스

- 이 레포의 스크립트·문서: **GPL-3.0-or-later** (LICENSE 참고)
- 엔진은 CodeWeavers 공개 Wine 소스(GPL/LGPL)로 빌드. 소스: `media.codeweavers.com/pub/crossover/source/`
- 미포함(앞으로도): 애플 D3DMetal/GPTK(재배포 금지), CrossOver 앱 바이너리, 블리자드 파일 일체
- 본 프로젝트는 CodeWeavers·Apple·Blizzard와 무관합니다. Battle.net과 Diablo는 Blizzard Entertainment의 상표입니다.

## 게임 호환성 결과 제보

맥에서 게임을 실행해 보셨나요? 성공·부분 작동·실패 결과를 게임, 스토어, 맥 모델, macOS, Soju 설정과 함께 남겨 주세요. GitHub 로그인이 필요하며 제보 내용은 공개됩니다.

[게임 호환성 결과 제보](https://github.com/BCD1210/soju/issues/new?template=compatibility.yml)
