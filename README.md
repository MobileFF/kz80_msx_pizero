# KZ80 MSX VDP + メモリ for RP2350-PiZero

KZ80基板で組んだ偽MSX1（kuninet氏の [KZ80基板たちで偽MSX1](https://kuninet.org/2024/04/28/kz80%E5%9F%BA%E6%9D%BF%E3%81%9F%E3%81%A1%E3%81%A7%E5%81%BDmsx1/)）の
**VDPボード（KZ80-TMS9918A）とメモリボード（KZ80-MSXMEM）** を、
Waveshare **RP2350-PiZero** 1台で置き換えるファームウェアです。

- TMS9918A を [vrEmuTms9918](https://github.com/visrealm/vrEmuTms9918) でエミュレートし、基板内蔵の mini-HDMI から 640×480@60Hz で出力（[PicoDVI](https://github.com/Wren6991/PicoDVI) の libdvi、PIO+DMA）
- スロット0の ROM 32KB（MSX BIOS+BASIC）とスロット3の RAM 64KB を内蔵 SRAM で応答
- 外付け部品は 74HC32・74HC148・74HCT125 の3個と抵抗・コンデンサのみ

> **状態: 段階5まで実機で動作確認済み**（KZ80-CPUB REV3、水晶 3.579545MHz）。BASIC の起動とリセットを確認しています。
> 下記の「立ち上げ手順」に沿って段階的に確認してください。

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

配線と外付けロジックの詳細は **[doc/hardware.md](doc/hardware.md)** を参照してください。

## ビルド

必要なもの: [Pico SDK](https://github.com/raspberrypi/pico-sdk) 2.1.0 以降、`arm-none-eabi-gcc`、CMake、Ninja

```bash
export PICO_SDK_PATH=/path/to/pico-sdk
./build.sh 2                    # 段階2: モニタのみ
./build.sh 3                    # 段階3: VDP
./build.sh 4 path/to/msx.rom    # 段階4: VDP + ROM
./build.sh 5 path/to/msx.rom    # 段階5: VDP + ROM + RAM
```

- 出力は `firmware/kz80_msx_pizero_stage<N>.uf2`。段階2・3はビルド済みのものを同梱しています。
- ROM は **ちょうど32KB**（0000h〜7FFFh、MSX BIOS + BASIC）のイメージが必要です。ROM はリポジトリに含めていません。
  手持ちの実機の吸い出しや、[C-BIOS](https://cbios.sourceforge.net/) の MSX1 用メインROMなどを用意してください。
- `-DKZ80_INT_ACTIVE_LOW=ON` で INT をアクティブLowに変更できます（標準はアクティブHigh）。

## 書き込み

RP2350-PiZero の **Key1（BOOT）を押しながら USB-C（電源・書き込み側）を接続** すると USB ドライブとして見えるので、`.uf2` をコピーします。

## 立ち上げ手順（段階的に置き換える）

| 段階 | ファームウェア | 外すもの | 確認すること |
|---|---|---|---|
| 1 | stage2 | （PiZero単体） | HDMI にカラーバーが出る |
| 2 | stage2 | なし（PiZero をバスに追加） | `g`・`l` でバスの信号を観測。アドレス、データ、アクセス種別、`$98/$99` へのアクセスが正しく見える |
| 3 | stage3 | KZ80-TMS9918A | BASIC の起動画面が HDMI に出る |
| 4 | stage4 | MSXMEM の 28C256 | ROM を PiZero から出して起動する |
| 5 | stage5 | KZ80-MSXMEM | RAM も PiZero で動く |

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
| `doc/` | 配線・ハードウェア資料 |
| `firmware/` | ビルド済み `.uf2` |

## ライセンス

このプロジェクトのコードは MIT ライセンスです（`LICENSE`）。同梱ライブラリはそれぞれのライセンスに従います。
