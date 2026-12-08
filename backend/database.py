from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

# データベースの保存場所（classroom_appフォルダ直下に classroom.db が作られます）
SQLALCHEMY_DATABASE_URL = "sqlite:///./classroom.db"

# データベースと通信するエンジンを作成
# check_same_thread=False は、FastAPIでSQLiteを安全に使うためのおまじないです
engine = create_engine(
    SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
)

# データベースを操作するための作業窓口（セッション）を作る工場
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# これから作る全テーブル設計図の「親クラス（土台）」
Base = declarative_base()


# APIが呼ばれるたびにDBの窓口を開き、処理が終わったら確実に閉じる関数
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()