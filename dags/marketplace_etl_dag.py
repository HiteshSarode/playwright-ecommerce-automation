"""
Airflow DAG — Daily Marketplace Data Extraction

Runs three platform extractors in parallel, then signals downstream
cleaning/loading tasks that raw files are available in S3.

Schedule: daily at 06:00 IST (00:30 UTC)
"""

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.operators.empty import EmptyOperator


default_args = {
    "owner": "data-team",
    "depends_on_past": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
    "execution_timeout": timedelta(hours=1),
}

with DAG(
    dag_id="marketplace_daily_extract",
    default_args=default_args,
    description="Extract daily sales reports from Amazon, Flipkart, and Myntra",
    schedule_interval="30 0 * * *",  # 06:00 IST
    start_date=datetime(2025, 1, 1),
    catchup=False,
    tags=["marketplace", "extract"],
) as dag:

    start = EmptyOperator(task_id="start")
    end   = EmptyOperator(task_id="end")

    def run_amazon_extract(**context):
        import asyncio
        from examples.amazon_vendor_sales import main
        asyncio.run(main())

    def run_flipkart_extract(**context):
        import asyncio
        from examples.flipkart_seller_sales import main
        asyncio.run(main())

    def run_myntra_extract(**context):
        import asyncio
        from examples.myntra_seller_sales import main
        asyncio.run(main())

    amazon_task = PythonOperator(
        task_id="extract_amazon_vendor_sales",
        python_callable=run_amazon_extract,
    )

    flipkart_task = PythonOperator(
        task_id="extract_flipkart_seller_sales",
        python_callable=run_flipkart_extract,
    )

    myntra_task = PythonOperator(
        task_id="extract_myntra_sjit_orders",
        python_callable=run_myntra_extract,
    )

    # All three run in parallel after start
    start >> [amazon_task, flipkart_task, myntra_task] >> end
