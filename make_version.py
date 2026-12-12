# データを直したら実行：各JSONの version を集めて version.json を作る（アプリは起動時にこれだけ見る）
import json,glob
files={f:json.load(open(f)).get('version') for f in sorted(glob.glob('*.json')) if f!='version.json'}
json.dump({'files':files},open('version.json','w'),ensure_ascii=False,separators=(',',':'))
print(files)
