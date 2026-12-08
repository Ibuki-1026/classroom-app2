from datetime import datetime
from typing import Literal, Optional, List
from pydantic import BaseModel

# ユーザー新規登録時に受け取るデータ
class UserCreate(BaseModel):
    username: str
    email: str
    password: str
    role: Literal["teacher", "student"]  # "teacher" か "student" のみ許可


# ログイン時に受け取るデータ
class UserLogin(BaseModel):
    email: str
    password: str


# 画面側に返すユーザー情報（パスワードは絶対に含めない）
class UserResponse(BaseModel):
    id: int
    username: str
    email: str
    role: str
    xp: int
    rank: str

    # SQLAlchemyのデータをそのまま変換できるようにする設定
    model_config = {"from_attributes": True}


# ログイン成功時に返す「会員証（トークン）」とユーザー情報
class Token(BaseModel):
    access_token: str
    token_type: str
    user: UserResponse

from typing import Literal, Optional
from pydantic import BaseModel


# --- 既存の UserCreate 〜 Token はそのまま残してください ---


# クラス新規作成時に受け取るデータ（教師が入力）
class ClassCreate(BaseModel):
    name: str
    description: Optional[str] = None


# クラス参加時に受け取るデータ（生徒が入力）
class ClassJoin(BaseModel):
    invite_code: str


# 画面側に返すクラス情報
class ClassResponse(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    invite_code: str
    teacher_id: int

    model_config = {"from_attributes": True}

# --- お知らせ・コメント用スキーマ（今回追加） ---

# お知らせ・コメント投稿時に受け取るデータ
class ContentCreate(BaseModel):
    content: str


# 画面側に返すコメント情報
class CommentResponse(BaseModel):
    id: int
    announcement_id: int
    author_id: int
    author_name: str
    author_role: str
    content: str
    created_at: datetime


# 画面側に返すお知らせ情報（紐づくコメント一覧も含める）
class AnnouncementResponse(BaseModel):
    id: int
    class_id: int
    author_id: int
    author_name: str
    author_role: str
    content: str
    created_at: datetime
    comments: List[CommentResponse] = []

# --- 課題配布・提出用スキーマ（今回追加） ---

# 課題作成時に受け取るデータ（教師が入力）
class AssignmentCreate(BaseModel):
    title: str
    description: Optional[str] = None
    due_date: Optional[datetime] = None
    max_score: int = 100


# 画面側に返す課題情報
class AssignmentResponse(BaseModel):
    id: int
    class_id: int
    title: str
    description: Optional[str] = None
    due_date: Optional[datetime] = None
    max_score: int

    model_config = {"from_attributes": True}


# 画面側に返す提出情報
class SubmissionResponse(BaseModel):
    id: int
    assignment_id: int
    student_id: int
    student_name: str
    file_path: Optional[str] = None
    submitted_at: datetime
    score: Optional[int] = None
    feedback: Optional[str] = None
    status: str

# --- 採点・ゲーム風ランク用スキーマ（今回追加） ---

# 教師が採点するときに送るデータ
class GradeCreate(BaseModel):
    score: int
    feedback: Optional[str] = None


# 採点結果と、生徒の最新XP・ランクを返すデータ
class GradeResponse(BaseModel):
    submission: SubmissionResponse
    earned_xp: int
    current_xp: int
    current_rank: str


# クラス内ランキング（リーダーボード）1人分のデータ
class LeaderboardEntry(BaseModel):
    student_id: int
    username: str
    xp: int
    rank: str