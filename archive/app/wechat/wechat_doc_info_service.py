"""
Python version of WechatDocInfoService.java.

Dependencies:
    pip install requests

Environment variables:
    WECOM_CORP_ID
    WECOM_CORP_SECRET

Example:
    export WECOM_CORP_ID="wwxxxxxxxxxxxxxxxx"
    export WECOM_CORP_SECRET="xxxxxxxxxxxxxxxx"

Notes:
- The original Java source hard-coded an access token and corp secret.
  This Python version intentionally does not hard-code secrets.
- access_token is fetched dynamically with get_access_token().
"""

from __future__ import annotations

import os
from typing import Any, Optional

import requests


class WechatDocInfoService:
    BASE_URL = "https://qyapi.weixin.qq.com/cgi-bin"

    def __init__(
        self,
        corp_id: Optional[str] = None,
        corp_secret: Optional[str] = None,
        timeout: int = 30,
    ) -> None:
        self.corp_id = corp_id or os.getenv("WECOM_CORP_ID", "")
        self.corp_secret = corp_secret or os.getenv("WECOM_CORP_SECRET", "")
        self.timeout = timeout
        self.access_token: Optional[str] = None

        if not self.corp_id:
            raise ValueError(
                "缺少企业微信 CorpID，请通过 corp_id 参数或环境变量 WECOM_CORP_ID 提供。"
            )

        if not self.corp_secret:
            raise ValueError(
                "缺少企业微信应用 Secret，请通过 corp_secret 参数或环境变量 "
                "WECOM_CORP_SECRET 提供。"
            )

        self.session = requests.Session()
        self.session.headers.update(
            {
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
        )

    # ------------------------------------------------------------------
    # HTTP helpers
    # ------------------------------------------------------------------

    def _check_response(self, response: requests.Response) -> dict[str, Any]:
        if response.status_code != 200:
            raise RuntimeError(
                f"HTTP error {response.status_code}: {response.text}"
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise RuntimeError(
                f"接口返回的不是有效 JSON: {response.text}"
            ) from exc

        return data

    def _get_token(self) -> str:
        if not self.access_token:
            return self.get_access_token()
        return self.access_token

    def _get(
        self,
        path: str,
        *,
        params: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        response = self.session.get(
            f"{self.BASE_URL}{path}",
            params=params,
            timeout=self.timeout,
        )
        return self._check_response(response)

    def _post(
        self,
        path: str,
        payload: dict[str, Any],
        *,
        with_token: bool = True,
    ) -> dict[str, Any]:
        params = {}
        if with_token:
            params["access_token"] = self._get_token()

        response = self.session.post(
            f"{self.BASE_URL}{path}",
            params=params,
            json=payload,
            timeout=self.timeout,
        )
        return self._check_response(response)

    # ------------------------------------------------------------------
    # Access token
    # ------------------------------------------------------------------

    def get_access_token(self) -> str:
        """
        获取企业微信 access_token。
        """
        data = self._get(
            "/gettoken",
            params={
                "corpid": self.corp_id,
                "corpsecret": self.corp_secret,
            },
        )

        if data.get("errcode", 0) != 0:
            raise RuntimeError(
                f"获取 access_token 失败: "
                f"errcode={data.get('errcode')}, errmsg={data.get('errmsg')}"
            )

        token = data.get("access_token")
        if not token:
            raise RuntimeError(f"接口未返回 access_token: {data}")

        self.access_token = token
        return token

    # ------------------------------------------------------------------
    # Department / User
    # ------------------------------------------------------------------

    def get_department(self) -> dict[str, Any]:
        """
        获取部门列表。
        Java:
            GET /cgi-bin/department/list
        """
        return self._get(
            "/department/list",
            params={
                "access_token": self._get_token(),
            },
        )

    def get_dept_user(
        self,
        dept_id: str | int,
        *,
        fetch_child: bool = True,
    ) -> dict[str, Any]:
        """
        获取部门成员简单信息。

        :param dept_id: 部门 ID
        :param fetch_child: 是否递归获取子部门成员
        """
        return self._get(
            "/user/simplelist",
            params={
                "access_token": self._get_token(),
                "department_id": dept_id,
                "fetch_child": 1 if fetch_child else 0,
            },
        )

    # ------------------------------------------------------------------
    # WeDoc
    # ------------------------------------------------------------------

    def create_doc(
        self,
        doc_type: int,
        doc_name: str,
        admin_user: str,
    ) -> dict[str, Any]:
        """
        创建企业微信文档。

        doc_type:
            3  = 文档
            4  = 表格
            10 = 智能表格
            11 = 智能文档

        :param doc_name: 文档名，最多 255 个字符
        :param admin_user: 文档管理员 userid
        """
        payload = {
            "doc_type": doc_type,
            "doc_name": doc_name,
            "admin_users": [admin_user],
        }

        return self._post(
            "/wedoc/create_doc",
            payload,
        )

    def get_doc_schema(
        self,
        doc_id: str,
        query_type: str,
    ) -> dict[str, Any]:
        """
        查询文档 / 智能表格信息。

        query_type:
            base  -> 文档基础信息
            sheet -> 智能表格工作表信息
        """
        if query_type == "base":
            path = "/wedoc/get_doc_base_info"
        elif query_type == "sheet":
            path = "/wedoc/smartsheet/get_sheet"
        else:
            raise ValueError("不支持的查询类型，只支持 base 或 sheet")

        return self._post(
            path,
            {
                "docid": doc_id,
            },
        )

    def get_sheet_column(
        self,
        doc_id: str,
        sheet_id: str,
    ) -> dict[str, Any]:
        """
        获取智能表格字段定义。
        """
        return self._post(
            "/wedoc/smartsheet/get_fields",
            {
                "docid": doc_id,
                "sheet_id": sheet_id,
            },
        )

    def get_sheet_data(
        self,
        doc_id: str,
        sheet_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        """
        获取智能表格记录。

        Java 原始代码使用：
            limit = 2
            offset = 3

        这里改为参数化，默认 limit=100, offset=0。

        返回值中通常关注：
            total
            has_more
            next / offset / cursor（具体以企业微信当前接口返回为准）
            records
        """
        payload = {
            "docid": doc_id,
            "sheet_id": sheet_id,
            "limit": limit,
            "offset": offset,
        }

        return self._post(
            "/wedoc/smartsheet/get_records",
            payload,
        )


def print_result(title: str, data: dict[str, Any]) -> None:
    import json

    print(f"\n===== {title} =====")
    print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    service = WechatDocInfoService()

    # 1. 获取 token
    token = service.get_access_token()
    print("access_token 获取成功")

    # 2. 获取部门
    # print_result("部门列表", service.get_department())

    # 3. 获取部门成员
    # print_result("部门成员", service.get_dept_user("47"))

    # 4. 创建智能表格
    # result = service.create_doc(
    #     10,
    #     "代码添加的文档",
    #     "XuHaoBo",
    # )
    # print_result("创建文档", result)

    # 5. 查询基础信息
    # DOC_ID = "你的docid"
    # print_result(
    #     "文档基础信息",
    #     service.get_doc_schema(DOC_ID, "base"),
    # )

    # 6. 查询智能表格 Sheet
    # print_result(
    #     "Sheet 信息",
    #     service.get_doc_schema(DOC_ID, "sheet"),
    # )

    # 7. 查询字段
    # SHEET_ID = "你的sheet_id"
    # print_result(
    #     "字段信息",
    #     service.get_sheet_column(DOC_ID, SHEET_ID),
    # )

    # 8. 查询记录
    # print_result(
    #     "表格数据",
    #     service.get_sheet_data(
    #         DOC_ID,
    #         SHEET_ID,
    #         limit=100,
    #         offset=0,
    #     ),
    # )
