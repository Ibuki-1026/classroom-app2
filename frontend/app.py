import os
import streamlit as st
import requests

# バックエンド（FastAPI）の接続先URL
API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000")

# ページの基本設定
st.set_page_config(page_title="Original Classroom", page_icon="🎓", layout="wide")


# --- 記憶ボックス（session_state）の初期化 ---
if "token" not in st.session_state:
    st.session_state.token = None
if "user" not in st.session_state:
    st.session_state.user = None
if "selected_class" not in st.session_state:
    st.session_state.selected_class = None


# --- バックエンドと通信するための共通ヘルパー関数 ---
def api_request(method: str, endpoint: str, json_data: dict = None, files: dict = None):
    headers = {}
    if st.session_state.token:
        headers["Authorization"] = f"Bearer {st.session_state.token}"

    url = f"{API_BASE_URL}{endpoint}"
    try:
        response = requests.request(
            method, url, json=json_data, files=files, headers=headers
        )
        if response.status_code in (200, 201):
            return True, response.json()
        else:
            detail = response.json().get("detail", "エラーが発生しました")
            return False, detail
    except requests.exceptions.ConnectionError:
        return False, "バックエンドサーバーに接続できません。FastAPIが起動しているか確認してください。"


# --- 添付ファイル取得用ヘルパー関数 ---
def fetch_submission_file(submission_id: int):
    headers = {"Authorization": f"Bearer {st.session_state.token}"}
    url = f"{API_BASE_URL}/submissions/{submission_id}/download"
    res = requests.get(url, headers=headers)
    if res.status_code == 200:
        return res.content
    return None


# --- ゲーム風ランクの表示用ヘルパー関数 ---
def render_rank_card(user: dict):
    rank = user.get("rank", "Bronze")
    xp = user.get("xp", 0)

    rank_styles = {
        "Bronze":   {"icon": "🥉", "next_xp": 100,  "prev_xp": 0,    "next_name": "Silver"},
        "Silver":   {"icon": "🥈", "next_xp": 300,  "prev_xp": 100,  "next_name": "Gold"},
        "Gold":     {"icon": "🥇", "next_xp": 600,  "prev_xp": 300,  "next_name": "Platinum"},
        "Platinum": {"icon": "💎", "next_xp": 1000, "prev_xp": 600,  "next_name": "Diamond"},
        "Diamond":  {"icon": "👑", "next_xp": None, "prev_xp": 1000, "next_name": "MAX"},
    }
    info = rank_styles.get(rank, rank_styles["Bronze"])

    st.markdown(f"### {info['icon']} ランク: **{rank}**")
    st.write(f"累計経験値: **{xp} XP**")

    if info["next_xp"] is not None:
        progress = (xp - info["prev_xp"]) / (info["next_xp"] - info["prev_xp"])
        progress = min(max(progress, 0.0), 1.0)
        st.progress(progress)
        st.caption(f"次のランク（{info['next_name']}）まであと {info['next_xp'] - xp} XP！")
    else:
        st.progress(1.0)
        st.caption("最高ランク到達！おめでとうございます！")


# --- 共通サイドバー（プロフィール・ランク・ログアウト） ---
def render_sidebar():
    # 最新のXP・ランク情報をバックエンドと同期
    ok_me, latest_user = api_request("GET", "/users/me")
    if ok_me:
        st.session_state.user = latest_user
    user = st.session_state.user

    with st.sidebar:
        st.title("🎓 Classroom")
        role_badge = "👨‍🏫 教師" if user["role"] == "teacher" else "🎒 生徒"
        st.markdown(f"**{user['username']}** さん ({role_badge})")
        st.divider()

        if user["role"] == "student":
            render_rank_card(user)
            st.divider()

        if st.button("🚪 ログアウト", use_container_width=True):
            st.session_state.token = None
            st.session_state.user = None
            st.session_state.selected_class = None
            st.rerun()

    return user


# ==========================================
# 画面1：未ログイン時の「ログイン / 新規登録」画面
# ==========================================
def show_auth_page():
    st.title("🎓 Original Classroom")
    st.caption("ゲーム感覚でランクアップできる学習プラットフォーム")

    tab_login, tab_register = st.tabs(["🔑 ログイン", "📝 新規アカウント登録"])

    with tab_login:
        with st.form("login_form"):
            email = st.text_input("メールアドレス", placeholder="teacher@example.com")
            password = st.text_input("パスワード", type="password")
            submitted = st.form_submit_button("ログイン", use_container_width=True)

            if submitted:
                ok, res = api_request("POST", "/login", {"email": email, "password": password})
                if ok:
                    st.session_state.token = res["access_token"]
                    st.session_state.user = res["user"]
                    st.rerun()
                else:
                    st.error(res)

    with tab_register:
        with st.form("register_form"):
            new_username = st.text_input("ユーザー名", placeholder="yamada_taro")
            new_email = st.text_input("メールアドレス", placeholder="yamada@example.com")
            new_password = st.text_input("パスワード", type="password")
            role_label = st.radio("アカウント種別", ["生徒 (student)", "教師 (teacher)"], horizontal=True)
            role = "teacher" if "teacher" in role_label else "student"
            reg_submitted = st.form_submit_button("アカウントを作成", use_container_width=True)

            if reg_submitted:
                ok, res = api_request("POST", "/register", {
                    "username": new_username,
                    "email": new_email,
                    "password": new_password,
                    "role": role
                })
                if ok:
                    st.success("登録が完了しました！左の「ログイン」タブからログインしてください。")
                else:
                    st.error(res)


# ==========================================
# 画面2：ログイン後の「マイクラス一覧」画面
# ==========================================
def show_dashboard(user: dict):
    st.title("📚 マイクラス一覧")

    if user["role"] == "teacher":
        with st.expander("➕ 新しいクラスを作成する"):
            with st.form("create_class_form"):
                c_name = st.text_input("クラス名", placeholder="例：Webアプリ開発基礎")
                c_desc = st.text_area("クラスの説明", placeholder="例：PythonとFastAPIを学ぶクラスです")
                if st.form_submit_button("クラスを作成"):
                    ok, res = api_request("POST", "/classes", {"name": c_name, "description": c_desc})
                    if ok:
                        st.toast(f"クラスを作成しました！招待コード: {res['invite_code']}", icon="🎉")
                        st.rerun()
                    else:
                        st.error(res)
    else:
        with st.expander("🎟️ 招待コードでクラスに参加する"):
            with st.form("join_class_form"):
                code = st.text_input("6桁の招待コード", placeholder="例：A8K2P9")
                if st.form_submit_button("クラスに参加"):
                    ok, res = api_request("POST", "/classes/join", {"invite_code": code})
                    if ok:
                        st.toast(f"「{res['name']}」に参加しました！", icon="🎉")
                        st.rerun()
                    else:
                        st.error(res)

    st.divider()

    ok, classes = api_request("GET", "/classes")
    if not ok:
        st.error(classes)
        return

    if not classes:
        st.info("まだ参加・担当しているクラスがありません。上のメニューから作成または参加してみましょう！")
    else:
        cols = st.columns(2)
        for idx, cls in enumerate(classes):
            with cols[idx % 2]:
                with st.container(border=True):
                    st.subheader(cls["name"])
                    st.write(cls["description"] or "説明はありません")
                    if user["role"] == "teacher":
                        st.caption(f"🔑 招待コード: **`{cls['invite_code']}`**")
                    if st.button("クラスを開く ➡️", key=f"open_class_{cls['id']}", use_container_width=True):
                        st.session_state.selected_class = cls
                        st.rerun()


# ==========================================
# 画面3：クラス詳細画面（お知らせ / 課題・採点 / ランキング）
# ==========================================
def show_class_detail(user: dict, cls: dict):
    if st.button("⬅️ マイクラス一覧に戻る"):
        st.session_state.selected_class = None
        st.rerun()

    st.title(f"📖 {cls['name']}")
    st.caption(cls["description"] or "")
    if user["role"] == "teacher":
        st.info(f"🔑 生徒共有用の招待コード: **`{cls['invite_code']}`**")

    tab_stream, tab_assignments, tab_ranking = st.tabs([
        "📢 お知らせ・連絡",
        "📝 課題・提出・採点",
        "🏆 クラス内ランキング"
    ])

    # ------------------------------------------
    # タブ1：お知らせ投稿とコメント機能
    # ------------------------------------------
    with tab_stream:
        if user["role"] == "teacher":
            with st.form("new_announcement_form", clear_on_submit=True):
                ann_text = st.text_area("クラス全体へのお知らせを投稿", placeholder="連絡事項や資料の案内を入力...")
                if st.form_submit_button("投稿する"):
                    if ann_text.strip():
                        ok, res = api_request(
                            "POST",
                            f"/classes/{cls['id']}/announcements",
                            {"content": ann_text}
                        )
                        if ok:
                            st.toast("お知らせを投稿しました！", icon="📢")
                            st.rerun()
                        else:
                            st.error(res)

        ok, announcements = api_request("GET", f"/classes/{cls['id']}/announcements")
        if ok and announcements:
            for ann in announcements:
                with st.container(border=True):
                    st.markdown(f"**👨‍🏫 {ann['author_name']}** ・ `{ann['created_at'][:16].replace('T', ' ')}`")
                    st.write(ann["content"])

                    # コメント一覧の表示
                    if ann["comments"]:
                        st.markdown("---")
                        for c in ann["comments"]:
                            icon = "👨‍🏫" if c["author_role"] == "teacher" else "🎒"
                            st.markdown(f"> {icon} **{c['author_name']}**: {c['content']}")

                    # コメント入力フォーム
                    with st.form(f"comment_form_{ann['id']}", clear_on_submit=True):
                        c_col1, c_col2 = st.columns([5, 1])
                        with c_col1:
                            c_text = st.text_input("コメントを追加", label_visibility="collapsed", placeholder="コメントを入力...")
                        with c_col2:
                            if st.form_submit_button("送信", use_container_width=True):
                                if c_text.strip():
                                    ok_c, res_c = api_request(
                                        "POST",
                                        f"/announcements/{ann['id']}/comments",
                                        {"content": c_text}
                                    )
                                    if ok_c:
                                        st.rerun()
                                    else:
                                        st.error(res_c)
        elif ok:
            st.info("まだお知らせはありません。")

    # ------------------------------------------
    # タブ2：課題の配布・提出（ファイル添付）・採点
    # ------------------------------------------
    with tab_assignments:
        # 教師用：新規課題の作成フォーム
        if user["role"] == "teacher":
            with st.expander("➕ 新しい課題を配布する"):
                with st.form("create_assignment_form", clear_on_submit=True):
                    a_title = st.text_input("課題タイトル", placeholder="例：第2回 リストと辞書の演習")
                    a_desc = st.text_area("課題の内容・指示", placeholder="提出形式や注意点などを記入...")
                    col1, col2 = st.columns(2)
                    with col1:
                        a_due = st.date_input("提出期限")
                    with col2:
                        a_max = st.number_input("満点（スコア上限）", min_value=10, max_value=1000, value=100, step=10)

                    if st.form_submit_button("課題を配布する"):
                        if a_title.strip():
                            ok_a, res_a = api_request(
                                "POST",
                                f"/classes/{cls['id']}/assignments",
                                {
                                    "title": a_title,
                                    "description": a_desc,
                                    "due_date": f"{a_due}T23:59:59",
                                    "max_score": int(a_max)
                                }
                            )
                            if ok_a:
                                st.toast("新しい課題を配布しました！", icon="📝")
                                st.rerun()
                            else:
                                st.error(res_a)

        ok, assignments = api_request("GET", f"/classes/{cls['id']}/assignments")
        if ok and assignments:
            for assign in assignments:
                with st.container(border=True):
                    st.subheader(f"📄 {assign['title']}")
                    due_str = assign["due_date"][:10] if assign["due_date"] else "期限なし"
                    st.caption(f"提出期限: **{due_str}** ｜ 満点: **{assign['max_score']}点**")
                    st.write(assign["description"] or "")

                    # 提出状況を取得
                    ok_s, submissions = api_request("GET", f"/assignments/{assign['id']}/submissions")

                    # --- 生徒側の表示：課題の提出と採点結果の確認 ---
                    if user["role"] == "student":
                        my_sub = submissions[0] if (ok_s and submissions) else None

                        if my_sub:
                            if my_sub["status"] == "graded":
                                st.success(f"✅ 採点済み！ スコア: **{my_sub['score']} / {assign['max_score']} 点**")
                                if my_sub["feedback"]:
                                    st.info(f"💬 先生からのフィードバック:\n\n{my_sub['feedback']}")
                            else:
                                st.warning("📤 提出済み（先生の採点待ちです）")

                        # 採点前であれば提出（または再提出）フォームを表示
                        if not my_sub or my_sub["status"] != "graded":
                            with st.form(f"submit_form_{assign['id']}"):
                                uploaded_file = st.file_uploader(
                                    "課題ファイルを添付（任意）",
                                    key=f"file_{assign['id']}"
                                )
                                btn_label = "再提出する" if my_sub else "課題を提出する"
                                if st.form_submit_button(btn_label):
                                    files_payload = None
                                    if uploaded_file is not None:
                                        files_payload = {
                                            "file": (uploaded_file.name, uploaded_file.getvalue(), uploaded_file.type)
                                        }
                                    ok_sub, res_sub = api_request(
                                        "POST",
                                        f"/assignments/{assign['id']}/submit",
                                        files=files_payload
                                    )
                                    if ok_sub:
                                        st.toast("課題を提出しました！", icon="🚀")
                                        st.rerun()
                                    else:
                                        st.error(res_sub)

                    # --- 教師側の表示：生徒の提出一覧と採点フォーム ---
                    else:
                        st.markdown("#### 📥 生徒の提出一覧")
                        if not ok_s or not submissions:
                            st.caption("まだ提出した生徒はいません。")
                        else:
                            for sub in submissions:
                                with st.expander(
                                    f"🎒 {sub['student_name']} ｜ 状態: {'✅ 採点済 (' + str(sub['score']) + '点)' if sub['status'] == 'graded' else '⏳ 未採点'}"
                                ):
                                    st.caption(f"提出日時: {sub['submitted_at'][:16].replace('T', ' ')}")

                                    # 添付ファイルがあればダウンロードボタンを表示
                                    if sub["file_path"]:
                                        raw_name = os.path.basename(sub["file_path"])
                                        display_name = raw_name.split("_", 1)[1] if "_" in raw_name else raw_name
                                        file_bytes = fetch_submission_file(sub["id"])
                                        if file_bytes:
                                            st.download_button(
                                                label=f"📎 添付ファイルをダウンロード ({display_name})",
                                                data=file_bytes,
                                                file_name=display_name,
                                                key=f"dl_{sub['id']}"
                                            )

                                    # 採点・フィードバック入力フォーム
                                    with st.form(f"grade_form_{sub['id']}"):
                                        g_score = st.number_input(
                                            f"点数 (0 〜 {assign['max_score']})",
                                            min_value=0,
                                            max_value=assign["max_score"],
                                            value=sub["score"] if sub["score"] is not None else assign["max_score"]
                                        )
                                        g_feedback = st.text_area(
                                            "フィードバックコメント",
                                            value=sub["feedback"] or "",
                                            placeholder="良かった点や改善アドバイスを入力..."
                                        )
                                        if st.form_submit_button("採点を確定してXPを付与"):
                                            ok_g, res_g = api_request(
                                                "POST",
                                                f"/submissions/{sub['id']}/grade",
                                                {"score": int(g_score), "feedback": g_feedback}
                                            )
                                            if ok_g:
                                                st.balloons()
                                                st.toast(
                                                    f"採点完了！ +{res_g['earned_xp']} XP 付与（現在ランク: {res_g['current_rank']}）",
                                                    icon="🏆"
                                                )
                                                st.rerun()
                                            else:
                                                st.error(res_g)
        elif ok:
            st.info("まだ配布された課題はありません。")

    # ------------------------------------------
    # タブ3：クラス内ランクランキング（リーダーボード）
    # ------------------------------------------
    with tab_ranking:
        st.subheader("🏆 クラス内 XP ランキング")
        st.caption("課題を提出して高得点を獲得すると XP が貯まり、ランクがアップします！")

        ok_r, leaderboard = api_request("GET", f"/classes/{cls['id']}/leaderboard")
        if ok_r and leaderboard:
            rank_icons = {
                "Bronze": "🥉",
                "Silver": "🥈",
                "Gold": "🥇",
                "Platinum": "💎",
                "Diamond": "👑"
            }
            for idx, entry in enumerate(leaderboard, start=1):
                medal = {1: "🥇 1位", 2: "🥈 2位", 3: "🥉 3位"}.get(idx, f"{idx}位")
                r_icon = rank_icons.get(entry["rank"], "🥉")
                with st.container(border=True):
                    c1, c2, c3 = st.columns([2, 3, 2])
                    c1.markdown(f"### {medal}")
                    c2.markdown(f"**{entry['username']}**")
                    c3.markdown(f"{r_icon} **{entry['rank']}** (`{entry['xp']} XP`)")
        elif ok_r:
            st.info("まだクラスに参加している生徒がいません。")


# ==========================================
# アプリ全体の画面切り替え制御
# ==========================================
if st.session_state.token is None:
    show_auth_page()
else:
    current_user = render_sidebar()
    if st.session_state.selected_class is not None:
        show_class_detail(current_user, st.session_state.selected_class)
    else:
        show_dashboard(current_user)