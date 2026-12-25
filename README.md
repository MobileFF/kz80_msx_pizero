# KZ80 MSX VDP for RP2350-PiZero

*Firmware and an adapter board that replace the TMS9918A video board of a KZ80-based MSX1 clone with a Waveshare RP2350-PiZero (HDMI output). Documentation is in Japanese.*

KZ80基板で組んだ偽MSX1（kuninet氏の [KZ80基板たちで偽MSX1](https://kuninet.org/2024/04/28/kz80%E5%9F%BA%E6%9D%BF%E3%81%9F%E3%81%A1%E3%81%A7%E5%81%BDmsx1/)）の
**VDPボード（KZ80-TMS9918A）** を Waveshare **RP2350-PiZero** で置き換え、HDMI モニタに映すためのファームウェアです。

**MSX1 用と MSX2 用の両方があります**（同じソースで、ビルド時の「段階」で切り替えます）。

| | MSX1 用（正式版 = 段階3） | MSX2 用（開発中 = 段階7） |
|---|---|---|
| VDP | TMS9918A | V9938（SCREEN 0〜8、VDP コマンド） |
| メモリ | KZ80-MSXMEM をそのまま使う | PiZero が出す（KZ80-MSXMEM は外す。専用のメモリ基板を設計中） |
| 状態 | 実機で動作確認済み | MSX2 の BIOS と BASIC の起動、ゲーム（ハイドライド3）を実機で確認済み |
| ファームウェア | [ダウンロード](#ダウンロードmsx1-用tms9918a-版)できる | 自分で用意した ROM で[ビルド](#ビルド)する |

以下の説明は、断りがなければ MSX1 用（段階3）のものです。MSX2 用は [doc/msx2.md](doc/msx2.md) を参照してください。

- TMS9918A を [vrEmuTms9918](https://github.com/visrealm/vrEmuTms9918) でエミュレートし、基板内蔵の mini-HDMI から 640×480@60Hz で出力（[PicoDVI](https://github.com/Wren6991/PicoDVI) の libdvi、PIO+DMA）
- デバッグ用の選択肢として、スロット0の ROM 32KB とスロット3の RAM 64KB を内蔵 SRAM で応答させることもできます（段階4・5。KZ80-MSXMEM の代わり）
- USB シリアルのコンソールで、バスのアクセスを観測できます
- 外付け部品は 74HC32・74HC148・74HCT125 の3個と抵抗・コンデンサのみ

> **状態: 正式版（段階3）は実機で動作確認済み**（KZ80-CPUB REV3、水晶 3.579545MHz、KZ80-MSXMEM 併用）。デバッグ用の段階5も BASIC の起動とリセットを確認しています。
> 下記の「立ち上げ手順」に沿って段階的に確認してください。

## ダウンロード（MSX1 用・TMS9918A 版）

**[kz80_msx_pizero_stage3.uf2 をダウンロード](https://github.com/MobileFF/kz80_msx_pizero/raw/main/firmware/kz80_msx_pizero_stage3.uf2)**（正式版、ビルド不要）

- KZ80-MSXMEM と組み合わせる **MSX1 構成用** です。PiZero 用の ROM イメージを用意する必要はありません（MSX の BIOS は KZ80-MSXMEM の ROM を使います）。
- KZ80-CPUB の水晶は **3.579545MHz が必須** です（標準の 7.3728MHz では動きません）。
- 書き込み方: RP2350-PiZero の Key1（BOOT）を押しながら USB-C（電源・書き込み側）を PC につなぎ、現れた USB ドライブに `.uf2` をコピーします。
- 使うとき: **HDMI に画面が出てから、KZ80-CPUB のリセットを押してください。**
- 配線は [doc/hardware.md](doc/hardware.md)、初めて組むときの確認の順番は下の「立ち上げ手順」を参照してください。

V9938 版（MSX2 用、段階7）は BIOS の ROM イメージを含むため、配布していません。自分で用意した ROM で[ビルド](#ビルド)してください（[doc/msx2.md](doc/msx2.md)）。

## 構成

```
[KZ80-CPUB]──SBC8080バス──┬─[KZ80-MSXCTRG]  スロット選択・カートリッジ ── J3: SLT0#, SLT3#
                          ├─[KZ80-YM2149] / [KZ80-USBKBD]                      │
                          └─[74HC32 + 74HC148 + 74HCT125]←──────────────────────┘
                                   │ 40ピンヘッダ (GPIO0-27)
                             [RP2350-PiZero] ── mini-HDMI → モニタ
                                   └ USB-C: デバッグ用シリアル
```

| コア | 役割 |
|---|---|
| core0 | バス応答専用ループ（割り込み禁止・SRAM上で実行）。GPIOを1回読むとデータ・アドレス・アクセス種別がそろう |
| core1 | VDP の描画と HDMI 出力、空き時間に USB シリアルのコンソール |

配線と外付けロジックの詳細は **[doc/hardware.md](doc/hardware.md)**、部品表は **[doc/bom.md](doc/bom.md)** を参照してください。
KiCad の回路図と PCB（KZ80-TMS9918A と同じ外形）は [doc/kicad/](doc/kicad/) にあります。PCB は製造して、実機で動作を確認済みです。MSX2 用のメモリ基板（[doc/memboard/](doc/memboard/)）は、まだ製造・実機確認をしていません。

## ビルド

必要なもの: [Pico SDK](https://github.com/raspberrypi/pico-sdk) 2.1.0 以降、`arm-none-eabi-gcc`、CMake、Ninja

```bash
export PICO_SDK_PATH=/path/to/pico-sdk
./build.sh                      # 正式版（段階3: VDP）
./build.sh 2                    # 段階2: モニタのみ（立ち上げ・デバッグ用）
./build.sh 4 path/to/msx.rom    # 段階4: VDP + ROM（デバッグ用）
./build.sh 5 path/to/msx.rom    # 段階5: VDP + ROM + RAM（デバッグ用）
./build.sh 6 path/to/main.rom [path/to/sub.rom]   # 段階6: MSX2 のメモリ配置の試作（開発中）
./build.sh 7 path/to/main.rom [path/to/sub.rom]   # 段階7: 段階6 + V9938（開発中。MSX2 の ROM を渡すと MSX2 として起動）
```

- 出力は `firmware/kz80_msx_pizero_stage<N>.uf2`。**正式版は `kz80_msx_pizero_stage3.uf2`** です。段階2・3はビルド済みのもの（実機で確認したもの）を同梱しています。段階4・5は ROM イメージを含むため、配布していません。
- 段階4・5（デバッグ用）だけ、**ちょうど32KB**（0000h〜7FFFh、MSX BIOS + BASIC）の ROM イメージが必要です。ROM はリポジトリに含めていません。
  手持ちの実機の吸い出しや、[C-BIOS](https://cbios.sourceforge.net/) の MSX1 用メインROMなどを用意してください。
- `-DKZ80_INT_ACTIVE_LOW=ON` で INT をアクティブLowに変更できます（標準はアクティブHigh）。

## 書き込み

RP2350-PiZero の **Key1（BOOT）を押しながら USB-C（電源・書き込み側）を接続** すると USB ドライブとして見えるので、`.uf2` をコピーします。

## 立ち上げ手順

| 段階 | ファームウェア | 外すもの | 確認すること |
|---|---|---|---|
| 1 | stage2 | （PiZero単体） | HDMI にカラーバーが出る |
| 2 | stage2 | なし（PiZero をバスに追加） | `g`・`l` でバスの信号を観測。アドレス、データ、アクセス種別、`$98/$99` へのアクセスが正しく見える |
| 3 | **stage3（正式版）** | KZ80-TMS9918A | BASIC の起動画面が HDMI に出る |

段階3が完成形です。KZ80-MSXMEM はそのまま使います。

### デバッグ用の選択肢（KZ80-MSXMEM の代わり）

ROM や RAM を PiZero から出すと、MSXMEM 側の故障の切り分けや、ROM イメージの差し替えを試すのに使えます。

| 段階 | ファームウェア | 外すもの | 内容 |
|---|---|---|---|
| 4 | stage4 | MSXMEM の 28C256 | ROM を PiZero から出す |
| 5 | stage5 | KZ80-MSXMEM | ROM と RAM を PiZero から出す |
| 6 | stage6 | KZ80-MSXMEM | MSX2 のメモリ配置（スロット3の拡張、マッパー、時計 IC）を PiZero から出す。**開発中**（MSX1 の BIOS で動作確認済み）。[doc/msx2.md](doc/msx2.md) 参照 |
| 7 | stage7 | KZ80-MSXMEM | 段階6 の VDP を V9938（クリーンルーム実装）に置き換える。SCREEN 0〜8 と VDP コマンドに対応。**開発中**（MSX2 の BIOS で動作確認済み）。[doc/msx2.md](doc/msx2.md) 参照 |

- コンソールの `R`/`r`、`A`/`a` でも切り替えられますが、**切り替えるのは対応するチップや基板を外しているときだけ**にしてください。

- **元の基板やチップを外す前に、その機能を有効にしないでください。** 両方がバスを駆動してぶつかります。
- **電源投入時の注意**: PiZero の起動（HDMI 表示開始）には少し時間がかかります。
  その間 Z80 が先に動き出すと正しく起動しないので、**HDMI に画面が出てから CPUB のリセットを押してください**。
  （ヘッダのピンをすべてバスに使っているため、PiZero から Z80 をリセットする手段はありません）
- 電源の取り方は [doc/hardware.md](doc/hardware.md#電源の注意) を参照（ヘッダの5VピンはUSBのVBUSと直結）。

## USB シリアルコンソール

USB-C（電源・書き込み側）を PC につなぐと CDC シリアルとして見えます（ボーレート任意）。

| キー | 動作 |
|---|---|
| `h` / `?` | ヘルプ |
| `s` | 状態（各機能のオン/オフ、アクセス回数、VDP レジスタ、フレーム数、INT ピン） |
| `g` | GPIO のスナップショット（データ・アドレス・アクセス種別） |
| `l` | バスログ切替: オフ → I/O のみ → 全アクセス → オフ |
| `v` | VDP のオン/オフ |
| `R` / `r` | ROM オン / オフ |
| `A` / `a` | RAM オン / オフ |
| `x` | VDP リセット |
| `c` | カウンタのクリア |

全アクセスのログは量が多く、取りこぼした数は `s` の `drop` に出ます。

## 制限事項・未確認の点

- 段階5まで実機で動作を確認しました。**CPUB の水晶は 3.579545MHz が必須**です（7.3728MHz では動きません）。詳細と立ち上げ時の注意は [doc/hardware.md](doc/hardware.md#実機での確認結果) 参照。
- RES 信号は取り込んでいません。VDP はリセットしませんが、BIOS が起動時にレジスタを設定し直します。
- VDP のアクセスタイミング（実機の TMS9918A は連続アクセスに待ちが必要）は再現せず、常に即応答します。
- microSD、PIO-USB 用の USB-C、HDMI の音声は使っていません。

## ディレクトリ

| パス | 内容 |
|---|---|
| `src/` | ファームウェア本体（`bus.c`=core0、`video.c`=core1、`console.c`=USBコンソール） |
| `lib/libdvi/` | PicoDVI の libdvi（BSD-3-Clause、GPIO32以上対応の修正あり。`PROVENANCE.md` 参照） |
| `lib/vrEmuTms9918/` | TMS9918A エミュレータ（MIT、2コア共有のための修正あり。`PROVENANCE.md` 参照） |
| `boards/` | RP2350-PiZero（RP2350B）用のボード定義 |
| `doc/` | 配線・ハードウェア資料、部品表、回路図（SVG） |
| `doc/kicad/` | KiCad の回路図・PCB と、それを生成・検査するスクリプト |
| `firmware/` | ビルド済み `.uf2`（段階2・3のみ） |
| `rom/` | 段階4・5用の ROM イメージを置く場所（ROM 自体は git の管理外） |

## ライセンス

このプロジェクトのコードと資料は MIT ライセンスです（`LICENSE`）。同梱ライブラリはそれぞれのライセンスに従います（`lib/*/LICENSE`）。

KZ80 の各基板は kuninet 氏の設計です。このリポジトリには KZ80 基板の回路図などは含めていません。
MSX は MSX Licensing Corporation の商標です。
