# vrEmuTms9918 の出所

- 元プロジェクト: [visrealm/vrEmuTms9918](https://github.com/visrealm/vrEmuTms9918)（Troy Schrapel, MIT License）
- 取り込み元: MSXemu_pico2 の `src/msx/tms9918/`

## このプロジェクトでの変更点（`KZ80 port` コメント箇所）

- ステータスレジスタを2コア（core0=バス応答、core1=描画）で共有するため、更新をすべてアトミック操作に変更。
- F（フレーム）フラグは IE ビットに関係なく最終表示ライン後にセット（実機と同じ）。INT ピンは F AND IE で別途駆動。
- ライン0での status クリアを、未読の F フラグを残すよう変更（スプライト関連フラグのみクリア）。
