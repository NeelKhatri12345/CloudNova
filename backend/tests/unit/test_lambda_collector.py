"""
Unit tests for LambdaCollector — list, pagination, region, and error handling.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from botocore.exceptions import ClientError

from app.integrations.aws.collectors.lambda_fn import LambdaCollector
from app.integrations.aws.config import AWSAssumeRoleConfig, AWSSessionConfig
from app.integrations.aws.exceptions import AWSPermissionError, AWSIntegrationError
from app.schemas.inventory import ResourceType


def _make_collector() -> LambdaCollector:
    factory = MagicMock()
    return LambdaCollector(
        factory,
        assume_role_config=AWSAssumeRoleConfig(role_arn="arn:aws:iam::123456789012:role/CloudNova"),
        session_config=AWSSessionConfig(region_name="us-east-1"),
    )


def _sample_function(name: str = "my-function", region: str = "us-east-1") -> dict:
    account = "123456789012"
    return {
        "FunctionName": name,
        "FunctionArn": f"arn:aws:lambda:{region}:{account}:function:{name}",
        "Runtime": "python3.11",
        "Handler": "app.handler",
        "MemorySize": 128,
        "Timeout": 30,
        "LastModified": "2024-06-01T12:00:00.000+0000",
    }


def test_lambda_collector_discovers_function_in_us_east_1():
    collector = _make_collector()
    mock_client = MagicMock()
    mock_paginator = MagicMock()
    mock_client.get_paginator.return_value = mock_paginator
    mock_paginator.paginate.return_value = [{"Functions": [_sample_function()]}]
    mock_client.list_tags.return_value = {"Tags": {"env": "dev"}}

    with patch.object(collector, "_get_client", return_value=mock_client):
        resources = collector.collect("us-east-1")

    assert len(resources) == 1
    assert resources[0].resource_id == "my-function"
    assert resources[0].region == "us-east-1"
    assert resources[0].resource_type == ResourceType.LAMBDA_FUNCTION
    mock_client.get_paginator.assert_called_once_with("list_functions")


def test_lambda_collector_discovers_multiple_functions():
    collector = _make_collector()
    mock_client = MagicMock()
    mock_paginator = MagicMock()
    mock_client.get_paginator.return_value = mock_paginator
    mock_paginator.paginate.return_value = [
        {"Functions": [_sample_function("fn-a"), _sample_function("fn-b")]},
    ]
    mock_client.list_tags.return_value = {"Tags": {}}

    with patch.object(collector, "_get_client", return_value=mock_client):
        resources = collector.collect("us-east-1")

    assert len(resources) == 2
    assert {r.resource_id for r in resources} == {"fn-a", "fn-b"}


def test_lambda_collector_pagination():
    collector = _make_collector()
    mock_client = MagicMock()
    mock_paginator = MagicMock()
    mock_client.get_paginator.return_value = mock_paginator
    mock_paginator.paginate.return_value = [
        {"Functions": [_sample_function("page-one")]},
        {"Functions": [_sample_function("page-two")]},
    ]
    mock_client.list_tags.return_value = {"Tags": {}}

    with patch.object(collector, "_get_client", return_value=mock_client):
        resources = collector.collect("eu-west-1")

    assert len(resources) == 2
    assert all(r.region == "eu-west-1" for r in resources)


def test_lambda_collector_uses_regional_client():
    collector = _make_collector()

    with patch.object(collector, "_paginate", return_value=[]) as paginate_mock:
        with patch.object(collector, "_get_client", return_value=MagicMock()) as client_mock:
            collector.collect("ap-south-1")

    client_mock.assert_called_once_with(region_name="ap-south-1")
    paginate_mock.assert_called_once()


def test_lambda_collector_permission_error_is_not_swallowed():
    collector = _make_collector()
    mock_client = MagicMock()
    error = ClientError(
        {"Error": {"Code": "AccessDenied", "Message": "not authorized"}},
        "ListFunctions",
    )
    collector.client_factory.handle_client_error.side_effect = AWSPermissionError(
        "AccessDenied",
        service="lambda",
        operation="list_functions",
        aws_error_code="AccessDenied",
    )
    mock_client.get_paginator.return_value.paginate.side_effect = error

    with patch.object(collector, "_get_client", return_value=mock_client):
        with pytest.raises(AWSPermissionError):
            collector.collect("us-east-1")


def test_lambda_collector_raises_when_listed_functions_fail_normalization():
    collector = _make_collector()
    broken = {"FunctionArn": "arn:aws:lambda:us-east-1:123:function:broken"}

    with patch.object(collector, "_get_client", return_value=MagicMock()):
        with patch.object(collector, "_paginate", return_value=[broken]):
            with pytest.raises(AWSIntegrationError) as exc_info:
                collector.collect("us-east-1")

    assert "failed to record any" in str(exc_info.value).lower()


def test_lambda_collector_stores_region_on_each_resource():
    collector = _make_collector()
    mock_client = MagicMock()
    mock_client.get_paginator.return_value.paginate.return_value = [
        {"Functions": [_sample_function(region="us-west-2")]},
    ]
    mock_client.list_tags.return_value = {"Tags": {}}

    with patch.object(collector, "_get_client", return_value=mock_client):
        resources = collector.collect("us-west-2")

    assert resources[0].region == "us-west-2"
    assert "us-west-2" in resources[0].arn
