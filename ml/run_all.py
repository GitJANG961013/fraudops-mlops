"""ml/ 폴더에서 실행: python run_all.py  (RAW_DIR 환경변수로 Kaggle CSV 폴더 지정)

이미 champion 이 있으면 바꾸지 않는다. 바꾸려면: python run_all.py --set-champion
"""
from preprocessing import bronze, gold, silver
from training import package, train, visualize

if __name__ == "__main__":
    set_champion = package.champion_option("최초 학습 전체 실행")  # 잘못된 옵션은 학습 전에 알린다
    bronze.run()
    silver.run()
    gold.run()
    train.main()
    package.main(set_champion)   # artifacts/models/<버전>/ 서빙 묶음 검증 + MLflow serving/ + champion
    visualize.main()
