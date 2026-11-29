# libdvi の出所

- 元プロジェクト: [Wren6991/PicoDVI](https://github.com/Wren6991/PicoDVI) の `software/libdvi`（Luke Wren, BSD 3-Clause License, `LICENSE` 参照）
- 取り込み時のコミット: dccd738bfa9af75badcb32acde3e41bd6a3fa30a

## このプロジェクトでの変更点

- `dvi_serialiser.pio`: GPIO32以上（RP2350B）でも動くよう、ピンマスクを64ビット版API（`pio_sm_set_pins_with_mask64` 等）に変更。
  RP2350-PiZero の HDMI コネクタは GPIO32〜39 に配線されているため。`pio_set_gpio_base(pio, 16)` と併用する。
