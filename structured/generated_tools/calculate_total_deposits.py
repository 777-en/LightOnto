"""
计算指定机构在指定日期的各项存款总额。
各项存款包括：本外币公司存款日均余额、人民币公司存款日均余额、外币公司存款日均余额、
公司活期存款日均余额、公司定期存款日均余额、法人理财。
从das_kpi_fn_all_3表中按机构编码和数据日期查询这些指标值并求和。
"""

import json
from typing import Optional
from config.settings import get_settings
from structured.data.factory import create_datasource
from structured.semantic.ontology.registry import get_default_registry
from structured.semantic.query_engine import QueryEngine


def run(organ_code: str, data_date: str) -> str:
    """
    计算指定机构在指定日期的各项存款总额。

    Args:
        organ_code (str): 机构编码，如'001001'。必须是dam_par_organ表中存在的organ_code。
        data_date (str): 数据日期，格式为YYYYMMDD，如'20240101'。

    Returns:
        str: JSON字符串，包含机构编码、数据日期和各项存款总额。
    """
    settings = get_settings()
    datasource = create_datasource(settings.datasource_type, settings.datasource_url)
    registry = get_default_registry()
    registry.load_from_files(settings.ontology_definition_files)
    datasource.connect()
    query_engine = QueryEngine(datasource=datasource, registry=registry)

    sql = """
    SELECT 
        ORGAN_CODE,
        DATA_DATE,
        SUM(CASE WHEN CURR_CD = '994' THEN CAST(INDEX7 AS DECIMAL(30,6)) ELSE 0 END) AS kpi_daily_company_deposit_rmb_foreign,
        SUM(CASE WHEN CURR_CD = '001' THEN CAST(INDEX7 AS DECIMAL(30,6)) ELSE 0 END) AS kpi_daily_company_deposit_rmb,
        SUM(CASE WHEN CURR_CD = '992' THEN CAST(INDEX7 AS DECIMAL(30,6)) ELSE 0 END) AS kpi_daily_company_deposit_foreign,
        SUM(CAST(INDEX140 AS DECIMAL(30,6))) AS kpi_daily_company_demand_deposit,
        SUM(CAST(INDEX141 AS DECIMAL(30,6))) AS kpi_daily_company_time_deposit,
        SUM(CAST(INDEX22 AS DECIMAL(30,6))) AS kpi_corporate_wealth_management,
        SUM(
            CASE WHEN CURR_CD = '994' THEN CAST(INDEX7 AS DECIMAL(30,6)) ELSE 0 END +
            CASE WHEN CURR_CD = '001' THEN CAST(INDEX7 AS DECIMAL(30,6)) ELSE 0 END +
            CASE WHEN CURR_CD = '992' THEN CAST(INDEX7 AS DECIMAL(30,6)) ELSE 0 END +
            CAST(COALESCE(INDEX140, 0) AS DECIMAL(30,6)) +
            CAST(COALESCE(INDEX141, 0) AS DECIMAL(30,6)) +
            CAST(COALESCE(INDEX22, 0) AS DECIMAL(30,6))
        ) AS total_deposit
    FROM das_kpi_fn_all_3
    WHERE ORGAN_CODE = :organ_code
      AND DATA_DATE = :data_date
      AND (
        (CURR_CD = '994' AND INDEX7 IS NOT NULL) OR
        (CURR_CD = '001' AND INDEX7 IS NOT NULL) OR
        (CURR_CD = '992' AND INDEX7 IS NOT NULL) OR
        INDEX140 IS NOT NULL OR
        INDEX141 IS NOT NULL OR
        INDEX22 IS NOT NULL
      )
    GROUP BY ORGAN_CODE, DATA_DATE
    """

    params = {
        "organ_code": organ_code,
        "data_date": data_date
    }

    result = query_engine.execute(sql, params)
    
    if not result.rows:
        return json.dumps({
            "organ_code": organ_code,
            "data_date": data_date,
            "total_deposit": 0,
            "components": {
                "kpi_daily_company_deposit_rmb_foreign": 0,
                "kpi_daily_company_deposit_rmb": 0,
                "kpi_daily_company_deposit_foreign": 0,
                "kpi_daily_company_demand_deposit": 0,
                "kpi_daily_company_time_deposit": 0,
                "kpi_corporate_wealth_management": 0
            }
        }, ensure_ascii=False, default=str)
    
    row = result.rows[0]
    
    response = {
        "organ_code": row["ORGAN_CODE"],
        "data_date": row["DATA_DATE"],
        "total_deposit": float(row["total_deposit"]) if row["total_deposit"] is not None else 0,
        "components": {
            "kpi_daily_company_deposit_rmb_foreign": float(row["kpi_daily_company_deposit_rmb_foreign"]) if row["kpi_daily_company_deposit_rmb_foreign"] is not None else 0,
            "kpi_daily_company_deposit_rmb": float(row["kpi_daily_company_deposit_rmb"]) if row["kpi_daily_company_deposit_rmb"] is not None else 0,
            "kpi_daily_company_deposit_foreign": float(row["kpi_daily_company_deposit_foreign"]) if row["kpi_daily_company_deposit_foreign"] is not None else 0,
            "kpi_daily_company_demand_deposit": float(row["kpi_daily_company_demand_deposit"]) if row["kpi_daily_company_demand_deposit"] is not None else 0,
            "kpi_daily_company_time_deposit": float(row["kpi_daily_company_time_deposit"]) if row["kpi_daily_company_time_deposit"] is not None else 0,
            "kpi_corporate_wealth_management": float(row["kpi_corporate_wealth_management"]) if row["kpi_corporate_wealth_management"] is not None else 0
        }
    }
    
    return json.dumps(response, ensure_ascii=False, default=str)