# 手順書（先方向け）のソース

`guide.html` を Chrome ヘッドレスで PDF にしたものが、先方に渡す画像つき手順書です。

```sh
CH="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
# 図（SVG → PNG）
"$CH" --headless=new --disable-gpu --hide-scrollbars --default-background-color=FFFFFFFF \
  --force-device-scale-factor=2 --window-size=1200,330 --screenshot=fig1-flow.png fig1-flow.svg
# 手順書（HTML → PDF）
"$CH" --headless=new --disable-gpu --no-pdf-header-footer \
  --print-to-pdf=販売図面づくり_手順書.pdf guide.html
```

`sample-naka.png` / `sample-cover.png`（5章の見本）は実物件の出力なので、このリポジトリには置きません。
物件フォルダの `out/<日付>/naka.pdf`・`cover.pdf` を `pdftoppm -png -r 100` で PNG にし、
`sips -r 90` で90度回した `sample-naka-rot.png` / `sample-cover-rot.png` を guide.html の隣に置いてから PDF 化してください。

本文（テキスト版）は `../06_Codexアプリでの試し方.md`。Notion のページと同じ内容です。
