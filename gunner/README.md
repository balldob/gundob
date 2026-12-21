# Gunner Chat (gundob.com/gunner)

A chat page for Gunner, a small character-level language model built from scratch.
The model runs in the visitor's browser with ONNX Runtime Web, so there is no server and nothing typed leaves the device.

Files:
- `index.html`: the page
- `ort/`: ONNX Runtime Web 1.31.1 (WASM build), served locally
- `gunner.onnx` + `gunner.json`: the model and its alphabet. Make them from any Gunner checkpoint with
  `python export_web.py --ckpt bullet_evolved.pt --out web_model --name "Gunner Bullet (evolved)"`
  and copy both files here.

To swap in a newer Gunner later, replace those two files.
