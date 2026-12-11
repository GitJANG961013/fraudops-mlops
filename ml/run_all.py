"""ml/ 폴더에서 실행: python run_all.py  (RAW_DIR 환경변수로 Kaggle CSV 폴더 지정)"""
from preprocessing import bronze, gold, silver
from training import train, visualize

if __name__ == "__main__":
    bronze.run()
    silver.run()
    gold.run()
    train.main()
    visualize.main()
