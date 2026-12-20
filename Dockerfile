# AWS Lambda container image (Python 3.13)
FROM public.ecr.aws/lambda/python:3.13

COPY requirements.txt ${LAMBDA_TASK_ROOT}/
RUN pip install --no-cache-dir -r ${LAMBDA_TASK_ROOT}/requirements.txt

COPY config.py handler.py ${LAMBDA_TASK_ROOT}/
COPY bidding_agent/ ${LAMBDA_TASK_ROOT}/bidding_agent/
COPY pdf_agent/ ${LAMBDA_TASK_ROOT}/pdf_agent/
COPY services/ ${LAMBDA_TASK_ROOT}/services/
COPY user_data/ ${LAMBDA_TASK_ROOT}/user_data/

CMD ["handler.lambda_handler"]
