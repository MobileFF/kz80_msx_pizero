# rom/

デバッグ用の段階4・5でだけ使う ROM イメージを置く場所です（正式版の段階3では不要）。

- ちょうど 32KB（0000h〜7FFFh、MSX BIOS + BASIC）のファイルを置き、`./build.sh 5 rom/MSX.ROM` のように指定します。
- 手持ちの実機からの吸い出し、または [C-BIOS](https://cbios.sourceforge.net/) の MSX1 用メインROM を使ってください。
- `*.rom` / `*.bin`（大文字も）は `.gitignore` で除外しています。**ROM イメージや、それを組み込んだ段階4・5の `.uf2` はコミットしないでください。**
