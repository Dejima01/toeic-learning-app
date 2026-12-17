"""
ランキング（frontend/src/lib/rankingQuery.ts）が使うクエリを、本番の Firestore で1つずつ実行して確認する（読み取りのみ）。

Firestore エミュレータは複合インデックスの有無を検査しないため、インデックス不足は本番でしか分からない。
rankingQuery.ts のクエリや firestore.indexes.json を変えたら、インデックスのデプロイ後にこれを実行する。

Usage:
    py scripts/check_ranking_queries.py
"""

import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import firebase_admin
from firebase_admin import credentials, firestore
from google.cloud.firestore_v1.base_query import FieldFilter

SERVICE_ACCOUNT_PATH = Path(__file__).resolve().parent / "serviceAccount.json"
JST = timezone(timedelta(hours=9))


def main() -> None:
    firebase_admin.initialize_app(credentials.Certificate(str(SERVICE_ACCOUNT_PATH)))
    col = firestore.client().collection("leaderboard")
    t = (datetime.now(JST).date() - date(1970, 1, 1)).days

    def filters(kind: str, min_exclusive: int):
        q = col.where(filter=FieldFilter("hidden", "==", False))
        if kind == "streak":
            q = q.where(filter=FieldFilter("lastActiveDay", "in", [t - 1, t, t + 1]))
        return q.where(filter=FieldFilter(kind, ">", min_exclusive))

    def ordered(kind: str):
        return (filters(kind, 0)
                .order_by(kind, direction=firestore.Query.DESCENDING)
                .order_by(f"{kind}ReachedAt"))

    failures = 0
    for kind, label in (("streak", "連続記録"), ("longest", "最長記録")):
        rows = list(ordered(kind).limit(10).stream())
        print(f"[{label}] 上位10件: OK（{len(rows)} 件）")
        if not rows:
            print("  対象者がいないため、前後2人のクエリは確認できません")
            continue
        # 最後の行を「自分」とみなして、11位以下の人が通る処理を試す
        me = rows[-1]
        checks = {
            "自分の順位（count）": lambda: filters(kind, me.get(kind)).count().get()[0][0].value,
            "上の2人（endBefore + limitToLast）": lambda: len(ordered(kind).end_before(me).limit_to_last(2).get()),
            "下の2人（startAfter + limit）": lambda: len(list(ordered(kind).start_after(me).limit(2).stream())),
        }
        for name, run in checks.items():
            try:
                print(f"  {name}: OK（{run()}）")
            except Exception as e:  # noqa: BLE001
                failures += 1
                msg = str(e)
                link = msg[msg.find("https://"):].split()[0] if "https://" in msg else ""
                print(f"  {name}: NG {type(e).__name__} {link}")

    if failures:
        sys.exit(f"\n{failures} 件のクエリが失敗しました。表示されたリンクのインデックスを firestore.indexes.json に追加してください。")
    print("\nすべてのクエリが通りました。")


if __name__ == "__main__":
    main()
