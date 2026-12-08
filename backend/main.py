import secrets
import string
from typing import List
from fastapi import FastAPI, Depends, HTTPException, status
from sqlalchemy.orm import Session
from fastapi.responses import FileResponse

import os
import shutil
import uuid
from datetime import datetime
from typing import Optional
from fastapi import UploadFile, File

from backend.database import engine, get_db
from backend import models, schemas, auth

# テーブルを自動生成
models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="Original Classroom API")


# 英大文字と数字を組み合わせた6桁の招待コードを自動生成する関数
def generate_invite_code(db: Session, length: int = 6) -> str:
    characters = string.ascii_uppercase + string.digits
    while True:
        code = "".join(secrets.choice(characters) for _ in range(length))
        exists = db.query(models.Class).filter(models.Class.invite_code == code).first()
        if not exists:
            return code


@app.get("/")
def read_root():
    return {"message": "Classroom API is running!"}


# --- ユーザー認証系API ---

@app.post("/register", response_model=schemas.UserResponse, status_code=status.HTTP_201_CREATED)
def register_user(user_data: schemas.UserCreate, db: Session = Depends(get_db)):
    existing_email = db.query(models.User).filter(models.User.email == user_data.email).first()
    if existing_email:
        raise HTTPException(status_code=400, detail="このメールアドレスは既に登録されています")

    existing_username = db.query(models.User).filter(models.User.username == user_data.username).first()
    if existing_username:
        raise HTTPException(status_code=400, detail="このユーザー名は既に使われています")

    new_user = models.User(
        username=user_data.username,
        email=user_data.email,
        hashed_password=auth.get_password_hash(user_data.password),
        role=user_data.role
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user


@app.post("/login", response_model=schemas.Token)
def login_user(login_data: schemas.UserLogin, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == login_data.email).first()
    if not user or not auth.verify_password(login_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="メールアドレスまたはパスワードが間違っています",
        )

    access_token = auth.create_access_token(user_id=user.id)
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": user
    }


@app.get("/users/me", response_model=schemas.UserResponse)
def read_users_me(current_user: models.User = Depends(auth.get_current_user)):
    return current_user


# --- クラス作成・参加系API（今回追加） ---

# 1. クラス作成API（教師アカウントのみ実行可能）
@app.post("/classes", response_model=schemas.ClassResponse, status_code=status.HTTP_201_CREATED)
def create_class(
    class_data: schemas.ClassCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_teacher)
):
    invite_code = generate_invite_code(db)
    new_class = models.Class(
        name=class_data.name,
        description=class_data.description,
        invite_code=invite_code,
        teacher_id=current_user.id
    )
    db.add(new_class)
    db.commit()
    db.refresh(new_class)
    return new_class


# 2. 招待コードを使ったクラス参加API（生徒アカウントのみ実行可能）
@app.post("/classes/join", response_model=schemas.ClassResponse)
def join_class(
    join_data: schemas.ClassJoin,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    if current_user.role != "student":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="クラスへの参加は生徒アカウントのみ実行できます"
        )

    # 小文字で入力されても大文字に揃えて検索する
    code = join_data.invite_code.strip().upper()
    target_class = db.query(models.Class).filter(models.Class.invite_code == code).first()
    if not target_class:
        raise HTTPException(status_code=404, detail="招待コードが見つかりません")

    # すでに同じクラスに参加済みかチェック
    already_joined = db.query(models.Enrollment).filter(
        models.Enrollment.class_id == target_class.id,
        models.Enrollment.student_id == current_user.id
    ).first()
    if already_joined:
        raise HTTPException(status_code=400, detail="すでにこのクラスに参加しています")

    enrollment = models.Enrollment(
        class_id=target_class.id,
        student_id=current_user.id
    )
    db.add(enrollment)
    db.commit()
    return target_class


# 3. 自分が担当・参加しているクラス一覧を取得するAPI
@app.get("/classes", response_model=List[schemas.ClassResponse])
def get_my_classes(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    if current_user.role == "teacher":
        return db.query(models.Class).filter(models.Class.teacher_id == current_user.id).all()
    else:
        return (
            db.query(models.Class)
            .join(models.Enrollment, models.Class.id == models.Enrollment.class_id)
            .filter(models.Enrollment.student_id == current_user.id)
            .all()
        )

# --- お知らせ・コメント系API（今回追加） ---

# ユーザーが指定クラスの担当教師または参加生徒であるか確認するヘルパー関数
def verify_class_member(class_id: int, user: models.User, db: Session) -> models.Class:
    target_class = db.query(models.Class).filter(models.Class.id == class_id).first()
    if not target_class:
        raise HTTPException(status_code=404, detail="クラスが見つかりません")

    if user.role == "teacher":
        if target_class.teacher_id != user.id:
            raise HTTPException(status_code=403, detail="このクラスの担当教師ではありません")
    else:
        enrollment = db.query(models.Enrollment).filter(
            models.Enrollment.class_id == class_id,
            models.Enrollment.student_id == user.id
        ).first()
        if not enrollment:
            raise HTTPException(status_code=403, detail="このクラスに参加していません")

    return target_class


# 1. クラスにお知らせを投稿するAPI（担当教師のみ）
@app.post("/classes/{class_id}/announcements", response_model=schemas.AnnouncementResponse, status_code=status.HTTP_201_CREATED)
def create_announcement(
    class_id: int,
    data: schemas.ContentCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_teacher)
):
    verify_class_member(class_id, current_user, db)

    new_announcement = models.Announcement(
        class_id=class_id,
        author_id=current_user.id,
        content=data.content
    )
    db.add(new_announcement)
    db.commit()
    db.refresh(new_announcement)

    return {
        "id": new_announcement.id,
        "class_id": new_announcement.class_id,
        "author_id": current_user.id,
        "author_name": current_user.username,
        "author_role": current_user.role,
        "content": new_announcement.content,
        "created_at": new_announcement.created_at,
        "comments": []
    }


# 2. クラスのお知らせ一覧（コメント付き）を取得するAPI（教師・参加生徒）
@app.get("/classes/{class_id}/announcements", response_model=List[schemas.AnnouncementResponse])
def get_announcements(
    class_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    verify_class_member(class_id, current_user, db)

    # 新しい投稿が上に来るように並び替えて取得
    announcements = (
        db.query(models.Announcement)
        .filter(models.Announcement.class_id == class_id)
        .order_by(models.Announcement.created_at.desc())
        .all()
    )

    result = []
    for ann in announcements:
        author = db.query(models.User).filter(models.User.id == ann.author_id).first()
        comments_db = (
            db.query(models.Comment)
            .filter(models.Comment.announcement_id == ann.id)
            .order_by(models.Comment.created_at.asc())
            .all()
        )
        comment_list = []
        for c in comments_db:
            c_author = db.query(models.User).filter(models.User.id == c.author_id).first()
            comment_list.append({
                "id": c.id,
                "announcement_id": c.announcement_id,
                "author_id": c.author_id,
                "author_name": c_author.username if c_author else "不明",
                "author_role": c_author.role if c_author else "student",
                "content": c.content,
                "created_at": c.created_at
            })

        result.append({
            "id": ann.id,
            "class_id": ann.class_id,
            "author_id": ann.author_id,
            "author_name": author.username if author else "不明",
            "author_role": author.role if author else "teacher",
            "content": ann.content,
            "created_at": ann.created_at,
            "comments": comment_list
        })

    return result


# 3. お知らせにコメントを投稿するAPI（教師・参加生徒）
@app.post("/announcements/{announcement_id}/comments", response_model=schemas.CommentResponse, status_code=status.HTTP_201_CREATED)
def create_comment(
    announcement_id: int,
    data: schemas.ContentCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    announcement = db.query(models.Announcement).filter(models.Announcement.id == announcement_id).first()
    if not announcement:
        raise HTTPException(status_code=404, detail="お知らせが見つかりません")

    # そのお知らせが属するクラスのメンバーかチェック
    verify_class_member(announcement.class_id, current_user, db)

    new_comment = models.Comment(
        announcement_id=announcement_id,
        author_id=current_user.id,
        content=data.content
    )
    db.add(new_comment)
    db.commit()
    db.refresh(new_comment)

    return {
        "id": new_comment.id,
        "announcement_id": new_comment.announcement_id,
        "author_id": current_user.id,
        "author_name": current_user.username,
        "author_role": current_user.role,
        "content": new_comment.content,
        "created_at": new_comment.created_at
    }

# --- 課題配布・提出系API（今回追加） ---

UPLOAD_DIR = "backend/uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)


# 1. クラスに課題を配布するAPI（担当教師のみ）
@app.post("/classes/{class_id}/assignments", response_model=schemas.AssignmentResponse, status_code=status.HTTP_201_CREATED)
def create_assignment(
    class_id: int,
    data: schemas.AssignmentCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_teacher)
):
    verify_class_member(class_id, current_user, db)

    new_assignment = models.Assignment(
        class_id=class_id,
        title=data.title,
        description=data.description,
        due_date=data.due_date,
        max_score=data.max_score
    )
    db.add(new_assignment)
    db.commit()
    db.refresh(new_assignment)
    return new_assignment


# 2. クラスの課題一覧を取得するAPI（教師・参加生徒）
@app.get("/classes/{class_id}/assignments", response_model=List[schemas.AssignmentResponse])
def get_assignments(
    class_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    verify_class_member(class_id, current_user, db)

    return (
        db.query(models.Assignment)
        .filter(models.Assignment.class_id == class_id)
        .order_by(models.Assignment.id.desc())
        .all()
    )


# 3. 課題を提出するAPI（参加生徒のみ・ファイル添付対応）
@app.post("/assignments/{assignment_id}/submit", response_model=schemas.SubmissionResponse)
def submit_assignment(
    assignment_id: int,
    file: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    if current_user.role != "student":
        raise HTTPException(status_code=403, detail="課題の提出は生徒アカウントのみ実行できます")

    assignment = db.query(models.Assignment).filter(models.Assignment.id == assignment_id).first()
    if not assignment:
        raise HTTPException(status_code=404, detail="課題が見つかりません")

    # その課題のクラスに参加している生徒かチェック
    verify_class_member(assignment.class_id, current_user, db)

    saved_file_path = None
    if file and file.filename:
        # ファイル名の重複を防ぐためランダムIDを先頭に付けて保存
        unique_filename = f"{uuid.uuid4().hex}_{file.filename}"
        saved_file_path = os.path.join(UPLOAD_DIR, unique_filename)
        with open(saved_file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

    # すでに提出済みのデータがあるか確認（採点前なら再提出として上書き）
    existing = db.query(models.Submission).filter(
        models.Submission.assignment_id == assignment_id,
        models.Submission.student_id == current_user.id
    ).first()

    if existing:
        if existing.status == "graded":
            raise HTTPException(status_code=400, detail="すでに採点済みの課題は再提出できません")
        if saved_file_path:
            existing.file_path = saved_file_path
        existing.submitted_at = datetime.utcnow()
        db.commit()
        db.refresh(existing)
        submission = existing
    else:
        submission = models.Submission(
            assignment_id=assignment_id,
            student_id=current_user.id,
            file_path=saved_file_path,
            status="submitted"
        )
        db.add(submission)
        db.commit()
        db.refresh(submission)

    return {
        "id": submission.id,
        "assignment_id": submission.assignment_id,
        "student_id": submission.student_id,
        "student_name": current_user.username,
        "file_path": submission.file_path,
        "submitted_at": submission.submitted_at,
        "score": submission.score,
        "feedback": submission.feedback,
        "status": submission.status
    }


# 4. 課題の提出一覧を取得するAPI（教師は全員分、生徒は自分の提出分のみ）
@app.get("/assignments/{assignment_id}/submissions", response_model=List[schemas.SubmissionResponse])
def get_submissions(
    assignment_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    assignment = db.query(models.Assignment).filter(models.Assignment.id == assignment_id).first()
    if not assignment:
        raise HTTPException(status_code=404, detail="課題が見つかりません")

    verify_class_member(assignment.class_id, current_user, db)

    query = db.query(models.Submission).filter(models.Submission.assignment_id == assignment_id)
    if current_user.role == "student":
        query = query.filter(models.Submission.student_id == current_user.id)

    submissions = query.all()
    result = []
    for sub in submissions:
        student = db.query(models.User).filter(models.User.id == sub.student_id).first()
        result.append({
            "id": sub.id,
            "assignment_id": sub.assignment_id,
            "student_id": sub.student_id,
            "student_name": student.username if student else "不明",
            "file_path": sub.file_path,
            "submitted_at": sub.submitted_at,
            "score": sub.score,
            "feedback": sub.feedback,
            "status": sub.status
        })
    return result

# --- 採点・ゲーム風ランク系API（今回追加） ---

# 累計XPからランク名を判定する関数
def calculate_rank(xp: int) -> str:
    if xp >= 1000:
        return "Diamond"
    elif xp >= 600:
        return "Platinum"
    elif xp >= 300:
        return "Gold"
    elif xp >= 100:
        return "Silver"
    else:
        return "Bronze"


# 1. 提出された課題を採点し、生徒にXPとランクを付与するAPI（担当教師のみ）
@app.post("/submissions/{submission_id}/grade", response_model=schemas.GradeResponse)
def grade_submission(
    submission_id: int,
    grade_data: schemas.GradeCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_teacher)
):
    submission = db.query(models.Submission).filter(models.Submission.id == submission_id).first()
    if not submission:
        raise HTTPException(status_code=404, detail="提出データが見つかりません")

    assignment = db.query(models.Assignment).filter(models.Assignment.id == submission.assignment_id).first()
    # その課題のクラスの担当教師かチェック
    verify_class_member(assignment.class_id, current_user, db)

    # 点数が0点〜満点の範囲内に収まっているかチェック（バリデーション）
    if grade_data.score < 0 or grade_data.score > assignment.max_score:
        raise HTTPException(
            status_code=400,
            detail=f"点数は 0 〜 {assignment.max_score} の間で入力してください"
        )

    student = db.query(models.User).filter(models.User.id == submission.student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="生徒が見つかりません")

    # 獲得XPの計算（提出ボーナス20XP + 獲得スコア）
    new_earned_xp = 20 + grade_data.score
    if submission.status == "graded" and submission.score is not None:
        # 再採点の場合は、前回のXPとの差分だけ増減させる
        old_earned_xp = 20 + submission.score
        xp_diff = new_earned_xp - old_earned_xp
        student.xp = max(0, student.xp + xp_diff)
        earned_xp = xp_diff
    else:
        student.xp += new_earned_xp
        earned_xp = new_earned_xp

    # 新しい累計XPに合わせてランクを更新
    student.rank = calculate_rank(student.xp)

    # 提出データの採点結果を更新
    submission.score = grade_data.score
    submission.feedback = grade_data.feedback
    submission.status = "graded"

    db.commit()
    db.refresh(submission)
    db.refresh(student)

    return {
        "submission": {
            "id": submission.id,
            "assignment_id": submission.assignment_id,
            "student_id": submission.student_id,
            "student_name": student.username,
            "file_path": submission.file_path,
            "submitted_at": submission.submitted_at,
            "score": submission.score,
            "feedback": submission.feedback,
            "status": submission.status
        },
        "earned_xp": earned_xp,
        "current_xp": student.xp,
        "current_rank": student.rank
    }


# 2. クラス内の生徒XP・ランクランキング（リーダーボード）を取得するAPI
@app.get("/classes/{class_id}/leaderboard", response_model=List[schemas.LeaderboardEntry])
def get_class_leaderboard(
    class_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    verify_class_member(class_id, current_user, db)

    students = (
        db.query(models.User)
        .join(models.Enrollment, models.User.id == models.Enrollment.student_id)
        .filter(models.Enrollment.class_id == class_id)
        .order_by(models.User.xp.desc())
        .all()
    )

    return [
        {
            "student_id": s.id,
            "username": s.username,
            "xp": s.xp,
            "rank": s.rank
        }
        for s in students
    ]


# 3. 提出された添付ファイルをダウンロードするAPI（教師・提出した生徒本人）
@app.get("/submissions/{submission_id}/download")
def download_submission_file(
    submission_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    submission = db.query(models.Submission).filter(models.Submission.id == submission_id).first()
    if not submission or not submission.file_path:
        raise HTTPException(status_code=404, detail="添付ファイルが見つかりません")

    assignment = db.query(models.Assignment).filter(models.Assignment.id == submission.assignment_id).first()
    verify_class_member(assignment.class_id, current_user, db)

    if current_user.role == "student" and submission.student_id != current_user.id:
        raise HTTPException(status_code=403, detail="他の生徒のファイルはダウンロードできません")

    if not os.path.exists(submission.file_path):
        raise HTTPException(status_code=404, detail="サーバー上にファイルが存在しません")

    return FileResponse(path=submission.file_path, filename=os.path.basename(submission.file_path))