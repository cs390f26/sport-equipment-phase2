# Equipment

This is the Phase 2 implementation of the Equipment application. See the
**specs** repository for the product specifications (use cases, API, data
model, and related materials). In the specs, the data model originally was planned to be AWS Aurora. However, in this deployment RDS MySQL is used because this application is small: two tables and light traffic do not need Aurora.

The browser UI is static, Flask provides the JSON API, and AWS deployment uses RDS MySQL, an Application Load Balancer, and an Auto Scaling group.

## Documentation

| Doc                                      | Contents                                                                        |
| ---------------------------------------- | ------------------------------------------------------------------------------- |
| [Development setup](docs/development.md) | Virtualenv, install, requirements, `.env`, MySQL, run the app, pytest |
| [AWS deployment](docs/deploy.md)      | CloudFormation, S3 website, ALB/ASG, scaling, teardown                            |

## Updating the AWS application

Pushing Python code to GitHub does not update EC2 instances that are already
running. New code is downloaded only when userdata provisions a new instance,
and rerunning `aws cloudformation deploy` with an unchanged template does not
replace existing instances.

After pushing changes to `main`, run:

```bash
bash deploy/refresh_instances.sh "sport-equipment-phase2" "us-east-1"
```

The rolling instance refresh replaces ASG instances so they execute the latest
userdata and clone the latest `main` branch. Create the stack and the separate
website with [deploy.sh](deploy/deploy.sh). Delete the website and then the
stack with [teardown.sh](deploy/teardown.sh). Static UI changes can be uploaded
again with [create_website.sh](deploy/create_website.sh).

## Quick start

- Create a virtual environment and install dependencies
- Configure `.env` from `config/example.env`
- Start MySQL locally and create the `Equipment` and `Ticket` tables
- Run `python3 -m equipment.app` for the JSON API
- Run `python3 -m http.server 8000 --directory src/ui` and open [http://127.0.0.1:8000/equipment.html](http://127.0.0.1:8000/equipment.html)

See [Development setup](docs/development.md) for full steps.
