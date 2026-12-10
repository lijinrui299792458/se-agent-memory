
### 0619
1. 对几个docker环境的python版本进行了升级，为了正常安装ckg和tree-sitter-python：
- scikit-learn: 0.20 python 3.6 -> python 3.8 新建了Dockerfile_test
- scikit-learn: 0.21 python 3.6 -> python 3.8 新建了Dockerfile_test
- scikit-learn: 0.22 python 3.6 -> python 3.8 新建了Dockerfile_test
- django 3.0 python 3.6 -> python 3.8 新建了Dockerfile_test
- django 3.1 python 3.6 -> python 3.8 新建了Dockerfile_test
- django 3.2 python 3.6 -> python 3.8 新建了Dockerfile_test
- sympy 1.0 python -> 3.9 新建了Dockerfile_test

2. 对使用pyenv管理的环境添加了工具环境变量的支持

### 0620
1. 对使用pyenv管理的环境添加了pylsp环境变量的支持

docker push registry.example.com/swe-bench-django_django-testbed:4.1

docker push registry.example.com/swe-bench-django_django-testbed:5.0

docker push registry.example.com/swe-bench-django_django-testbed:4.0

docker push registry.example.com/swe-bench-django_django-testbed:3.0

docker push registry.example.com/swe-bench-django_django-testbed:4.2

docker push registry.example.com/swe-bench-django_django-testbed:3.1

docker push registry.example.com/swe-bench-django_django-testbed:3.2

docker push registry.example.com/swe-bench-scikit-learn_scikit-learn-testbed:0.20

docker push registry.example.com/swe-bench-scikit-learn_scikit-learn-testbed:0.21

docker push registry.example.com/swe-bench-scikit-learn_scikit-learn-testbed:0.22

docker push registry.example.com/swe-bench-scikit-learn_scikit-learn-testbed:1.3

docker push registry.example.com/swe-bench-psf_requests-testbed:0.14

docker push registry.example.com/swe-bench-psf_requests-testbed:2.4

docker push registry.example.com/swe-bench-psf_requests-testbed:2.7

docker push registry.example.com/swe-bench-psf_requests-testbed:2.3

docker push registry.example.com/swe-bench-psf_requests-testbed:2.10


