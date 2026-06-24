#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FC26 Unified Match Predictor v2.0 — 统一预测 JSON 格式化脚本

v2.0 新增功能：
    - 天气影响量化 (Weather Analysis) — WIS + 属性修正矩阵
    - 竞彩市场信号融合 (Jingcai Market Signal) — JMSI + 赔率偏差校准
    - 升级版爆冷分析 — 新增 WRF、JDF、情景 D
    - URI 公式升级为六因子模型

功能：
    1. 接收融合后的 FC26 引擎推演结果（含真实足球数据、天气、竞彩修正）。
    2. 组装为标准化的统一预测 JSON 输出（v2.0 Schema）。
    3. 内置数据验证（概率总和、OVR 范围、化学范围、WIS 范围等）。
    4. 支持命令行和 Python API 两种使用方式。

使用方式：
    # 方式一：Python API
    from format_output import UnifiedPrediction
    pred = UnifiedPrediction(home_team=..., away_team=..., ...)
    json_str = pred.to_json()

    # 方式二：命令行
    python format_output.py --home "England" --away "Croatia" \\
        --home-base-ovr 83.5 --home-adj-ovr 84.8 --home-chem 30 \\
        --away-base-ovr 82.1 --away-adj-ovr 81.3 --away-chem 24 \\
        --home-prob 0.48 --draw-prob 0.25 --away-prob 0.27 \\
        --expected-goals 2.8 --wis 25 --jmsi 65 -o report.json

"""

import json
import argparse
import sys
from datetime import datetime, timezone
from typing import Optional, Any


# ============================================================================
# 安全打印（兼容 Windows GBK 终端）
# ============================================================================

def _safe_print(text: str, file=None) -> None:
    """安全打印，自动处理终端编码限制。"""
    target = file or sys.stdout
    try:
        print(text, file=target)
    except UnicodeEncodeError:
        enc = target.encoding or "utf-8"
        print(text.encode(enc, errors="replace").decode(enc, errors="replace"),
              file=target)


# ============================================================================
# 数据模型
# ============================================================================

class TeamData:
    """单支球队的完整数据容器（含真实足球修正信息 + v2.0 天气属性修正）。"""

    def __init__(
        self,
        name: str,
        formation: str,
        base_ovr: float,
        adjusted_ovr: float,
        ovr_adjustments: list[dict],
        chemistry: int,
        morale: str,
        stamina_start: float,
        game_changers: list[dict],
        is_home: bool = True,
        custom_tactics: Optional[dict] = None,
        weather_modifiers: Optional[dict] = None,  # v2.0: {"PAC":0,"DRI":0,"PAS":0,"SHO":0,"PHY":0}
    ):
        self.name = name
        self.formation = formation
        self.base_ovr = base_ovr
        self.adjusted_ovr = adjusted_ovr
        self.ovr_adjustments = ovr_adjustments
        self.chemistry = chemistry
        self.morale = morale
        self.stamina_start = stamina_start
        self.game_changers = game_changers
        self.is_home = is_home
        self.custom_tactics = custom_tactics or {}
        self.weather_modifiers = weather_modifiers or {"PAC": 0, "DRI": 0, "PAS": 0, "SHO": 0, "PHY": 0}

    def to_dict(self) -> dict:
        result = {
            "name": self.name,
            "formation": self.formation,
            "base_ovr": round(self.base_ovr, 1),
            "adjusted_ovr": round(self.adjusted_ovr, 1),
            "ovr_adjustments": self.ovr_adjustments,
            "chemistry": self.chemistry,
            "morale": self.morale,
            "stamina_start": round(self.stamina_start, 1),
            "game_changers": self.game_changers,
            "is_home": self.is_home,
            "custom_tactics": self.custom_tactics,
            "weather_attribute_modifiers": self.weather_modifiers,
        }
        return result


class DataSources:
    """数据溯源记录——记录真实足球数据、FC26 参数、天气、竞彩的来源（v2.0）。"""

    def __init__(
        self,
        recent_form: dict,
        xg_data: dict,
        injuries: dict,
        h2h: dict,
        schedule: dict,
        fc26_tactics: dict,
        playstyle_matchups: dict,
        chemistry_breakdown: dict,
        weather_source: dict = None,  # v2.0
        jingcai_source: dict = None,  # v2.0
        tournament_context: dict = None,
    ):
        self.recent_form = recent_form
        self.xg_data = xg_data
        self.injuries = injuries
        self.h2h = h2h
        self.schedule = schedule
        self.fc26_tactics = fc26_tactics
        self.playstyle_matchups = playstyle_matchups
        self.chemistry_breakdown = chemistry_breakdown
        self.weather_source = weather_source or {}
        self.jingcai_source = jingcai_source or {}
        self.tournament_context = tournament_context or {}

    def to_dict(self) -> dict:
        result = {
            "real_world": {
                "recent_form": self.recent_form,
                "xG_data": self.xg_data,
                "injuries": self.injuries,
                "h2h": self.h2h,
                "schedule": self.schedule,
            },
            "fc26_parameters": {
                "custom_tactics": self.fc26_tactics,
                "playstyle_matchups": self.playstyle_matchups,
                "chemistry_breakdown": self.chemistry_breakdown,
            },
        }
        if self.weather_source:
            result["weather"] = self.weather_source
        if self.jingcai_source:
            result["jingcai"] = self.jingcai_source
        if self.tournament_context:
            result["tournament_context"] = self.tournament_context
        return result


class WeatherAnalysis:
    """v2.0 天气影响分析容器。"""

    def __init__(
        self,
        venue: str = "",
        temperature: dict = None,
        rainfall: dict = None,
        wind_speed: dict = None,
        humidity: dict = None,
        pressure: dict = None,
        altitude: dict = None,
        weather_impact_score: float = 0.0,
        wis_level: str = "Low",
        asymmetry_assessment: str = "",
        tactical_recommendations: list = None,
        draw_inclination_modifier: float = 1.0,
        goal_total_modifier: float = 1.0,
    ):
        self.venue = venue
        self.temperature = temperature or {"value": 0, "unit": "°C", "level": ""}
        self.rainfall = rainfall or {"value": 0, "unit": "mm/h", "level": ""}
        self.wind_speed = wind_speed or {"value": 0, "unit": "km/h", "level": ""}
        self.humidity = humidity or {"value": 0, "unit": "%", "level": ""}
        self.pressure = pressure or {"value": 0, "unit": "hPa"}
        self.altitude = altitude or {"value": 0, "unit": "m"}
        self.wis = weather_impact_score
        self.wis_level = wis_level
        self.asymmetry = asymmetry_assessment
        self.tactical_recommendations = tactical_recommendations or []
        self.draw_mod = draw_inclination_modifier
        self.goal_mod = goal_total_modifier

    def to_dict(self) -> dict:
        return {
            "venue": self.venue,
            "conditions": {
                "temperature": self.temperature,
                "rainfall": self.rainfall,
                "wind_speed": self.wind_speed,
                "humidity": self.humidity,
                "pressure": self.pressure,
                "altitude": self.altitude,
            },
            "weather_impact_score": round(self.wis, 1),
            "wis_level": self.wis_level,
            "asymmetry_assessment": self.asymmetry,
            "tactical_recommendations": self.tactical_recommendations,
            "draw_inclination_modifier": round(self.draw_mod, 2),
            "goal_total_modifier": round(self.goal_mod, 2),
        }


class JingcaiMarketAnalysis:
    """v2.0 竞彩市场信号分析容器。"""

    def __init__(
        self,
        odds_available: bool = False,
        spf_odds: dict = None,
        payout_rate: float = 0.0,
        implied_probabilities: dict = None,
        fc26_vs_market_deviation: dict = None,
        handicap: dict = None,
        top_score_odds: list = None,
        total_goals_signal: dict = None,
        jmsi: dict = None,
        fc26_final_adjustment: dict = None,
    ):
        self.available = odds_available
        self.spf_odds = spf_odds or {"home": 0.0, "draw": 0.0, "away": 0.0}
        self.payout = payout_rate
        self.implied = implied_probabilities or {"home": 0.0, "draw": 0.0, "away": 0.0}
        self.deviation = fc26_vs_market_deviation or {"home": 0.0, "draw": 0.0, "away": 0.0}
        self.handicap = handicap or {"line": 0, "favorite": "", "odds_favorite": 0.0, "odds_underdog": 0.0}
        self.top_scores = top_score_odds or []
        self.total_goals = total_goals_signal or {"market_expected": 0.0, "fc26_expected": 0.0, "deviation": 0.0}
        self.jmsi = jmsi or {"consensus_score": 0, "deviation_score": 0, "total": 0, "level": ""}
        self.adjustment = fc26_final_adjustment or {"fc26_weight": 0.75, "jingcai_weight": 0.0, "trust_coefficient": 0.0}

    def to_dict(self) -> dict:
        return {
            "odds_available": self.available,
            "spf_odds": self.spf_odds,
            "payout_rate": round(self.payout, 4),
            "implied_probabilities": {k: round(v, 4) for k, v in self.implied.items()},
            "fc26_vs_market_deviation": {k: round(v, 4) for k, v in self.deviation.items()},
            "handicap": self.handicap,
            "top_score_odds": self.top_scores,
            "total_goals_signal": self.total_goals,
            "jmsi": self.jmsi,
            "fc26_final_adjustment": self.adjustment,
        }


class DimensionResult:
    """单个推演维度的结果。"""

    def __init__(self, name: str, home_score: float, away_score: float,
                 weight: float, details: str = ""):
        self.name = name
        self.home_score = home_score
        self.away_score = away_score
        self.weight = weight
        self.details = details

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "home_score": round(self.home_score, 2),
            "away_score": round(self.away_score, 2),
            "weight": self.weight,
            "details": self.details,
        }


class Prediction:
    """预测结果容器。"""

    def __init__(
        self,
        home_win: float,
        draw: float,
        away_win: float,
        ci_90: dict[str, list[float]],
        most_likely_scores: list[dict],
        expected_goals: float,
        match_tempo: str,
        key_battles: list[dict],
    ):
        self.home_win = home_win
        self.draw = draw
        self.away_win = away_win
        self.ci_90 = ci_90
        self.most_likely_scores = most_likely_scores
        self.expected_goals = expected_goals
        self.match_tempo = match_tempo
        self.key_battles = key_battles

    def to_dict(self) -> dict:
        return {
            "home_win": round(self.home_win, 4),
            "draw": round(self.draw, 4),
            "away_win": round(self.away_win, 4),
            "confidence_interval_90": self.ci_90,
            "most_likely_scores": self.most_likely_scores,
            "expected_total_goals": round(self.expected_goals, 2),
            "match_tempo": self.match_tempo,
            "key_battles": self.key_battles,
        }


class UpsetAnalysis:
    """爆冷风险分析结果（v2.0 — 2026世界杯复盘修订 + 天气 + 竞彩）。"""

    def __init__(
        self,
        favorite_name: str,
        underdog_name: str,
        favorite_vulnerability_score: float,
        favorite_vulnerability_signals: list[dict],
        underdog_threat_score: float,
        underdog_threat_signals: list[dict],
        upset_risk_index: float,
        upset_risk_level: str,
        upset_probability_range: tuple[float, float],
        original_favorite_win: float,
        adjusted_favorite_win: float,
        upset_scenarios: list[dict],
        goalkeeper_asymmetry_factor: float = 0.0,
        weather_risk_factor: float = 0.0,      # v2.0: WRF
        jingcai_divergence_factor: float = 0.0,  # v2.0: JDF
        tournament_context: Optional[dict] = None,
        age_decline_signals: Optional[list[dict]] = None,
    ):
        self.favorite_name = favorite_name
        self.underdog_name = underdog_name
        self.fvs = favorite_vulnerability_score
        self.fvs_signals = favorite_vulnerability_signals
        self.uts = underdog_threat_score
        self.uts_signals = underdog_threat_signals
        self.uri = upset_risk_index
        self.uri_level = upset_risk_level
        self.uri_range = upset_probability_range
        self.orig_fav = original_favorite_win
        self.adj_fav = adjusted_favorite_win
        self.scenarios = upset_scenarios
        self.gaf = goalkeeper_asymmetry_factor
        self.wrf = weather_risk_factor           # v2.0
        self.jdf = jingcai_divergence_factor     # v2.0
        self.tournament_context = tournament_context or {}
        self.age_decline_signals = age_decline_signals or []

    def to_dict(self) -> dict:
        prob_shift = self.orig_fav - self.adj_fav
        result = {
            "favorite_identified": self.favorite_name,
            "underdog_identified": self.underdog_name,
            "favorite_vulnerability_score": round(self.fvs, 1),
            "favorite_vulnerability_signals": self.fvs_signals,
            "underdog_threat_score": round(self.uts, 1),
            "underdog_threat_signals": self.uts_signals,
            "goalkeeper_asymmetry_factor": round(self.gaf, 1),
            "weather_risk_factor": round(self.wrf, 1),
            "jingcai_divergence_factor": round(self.jdf, 1),
            "upset_risk_index": round(self.uri, 1),
            "upset_risk_level": self.uri_level,
            "upset_probability_range": [round(self.uri_range[0], 2), round(self.uri_range[1], 2)],
            "probability_adjustment": {
                "original_favorite_win": round(self.orig_fav, 4),
                "adjusted_favorite_win": round(self.adj_fav, 4),
                "probability_shift_to_draw": round(prob_shift * 0.55, 4),
                "probability_shift_to_underdog": round(prob_shift * 0.45, 4),
            },
            "upset_scenarios": self.scenarios,
            "uri_formula": "0.30×FVS + 0.30×UTS + 0.15×GAF + 0.10×WRF + 0.05×JDF + 0.10×Environment",
        }
        if self.tournament_context:
            result["tournament_context"] = self.tournament_context
        if self.age_decline_signals:
            result["age_decline_signals"] = self.age_decline_signals
        return result


# ============================================================================
# 核心类：统一预测报告
# ============================================================================

class UnifiedPrediction:
    """
    FC26 统一预测报告 v2.0。

    包含：
    - 双方球队数据（含真实足球修正 + 天气属性修正）
    - 天气影响分析
    - 竞彩市场信号分析
    - 数据溯源
    - 五维推演结果
    - 最终预测
    - 爆冷风险分析（v2.0 六因子 URI）
    - 风险因素
    """

    def __init__(
        self,
        home_team: TeamData,
        away_team: TeamData,
        data_sources: DataSources,
        dimensions: list[DimensionResult],
        prediction: Prediction,
        risk_factors: list[dict],
        upset_analysis: Optional[UpsetAnalysis] = None,
        weather_analysis: Optional[WeatherAnalysis] = None,    # v2.0
        jingcai_analysis: Optional[JingcaiMarketAnalysis] = None,  # v2.0
        confidence_level: str = "Medium",
    ):
        self.home_team = home_team
        self.away_team = away_team
        self.data_sources = data_sources
        self.dimensions = dimensions
        self.prediction = prediction
        self.risk_factors = risk_factors
        self.upset_analysis = upset_analysis
        self.weather_analysis = weather_analysis        # v2.0
        self.jingcai_analysis = jingcai_analysis        # v2.0
        self.confidence_level = confidence_level
        self.generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def to_dict(self) -> dict:
        result = {
            "match_id": self._generate_match_id(),
            "predictor": "FC26 Unified Match Predictor v2.0",
            "simulation_count": 1000,
            "teams": {
                "home": self.home_team.to_dict(),
                "away": self.away_team.to_dict(),
            },
            "data_sources": self.data_sources.to_dict(),
            "dimensions": {d.name: d.to_dict() for d in self.dimensions},
            "prediction": self.prediction.to_dict(),
            "risk_factors": self.risk_factors,
            "generated_at": self.generated_at,
            "confidence_level": self.confidence_level,
        }
        if self.weather_analysis is not None:
            result["weather_analysis"] = self.weather_analysis.to_dict()
        if self.jingcai_analysis is not None:
            result["jingcai_market_analysis"] = self.jingcai_analysis.to_dict()
        if self.upset_analysis is not None:
            result["upset_analysis"] = self.upset_analysis.to_dict()
        return result

    def to_json(self, indent: int = 2, ensure_ascii: bool = False) -> str:
        data = self.to_dict()
        errors = self.validate()
        if errors:
            data["_validation_warnings"] = errors
        return json.dumps(data, indent=indent, ensure_ascii=ensure_ascii)

    def save(self, filepath: str, indent: int = 2) -> None:
        json_str = self.to_json(indent=indent)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(json_str)
        _safe_print(f"[OK] 统一预测报告已保存至: {filepath}")

    def validate(self) -> list[str]:
        errors = []

        # 概率总和
        total = self.prediction.home_win + self.prediction.draw + self.prediction.away_win
        if abs(total - 1.0) > 0.005:
            errors.append(f"预测概率总和为 {total:.4f}，应接近 1.0")

        # OVR 范围
        for label, team in [("主队", self.home_team), ("客队", self.away_team)]:
            for ovr_field, ovr_val in [("base_ovr", team.base_ovr), ("adjusted_ovr", team.adjusted_ovr)]:
                if not (40 <= ovr_val <= 99):
                    errors.append(f"{label}「{team.name}」{ovr_field} = {ovr_val} 超出合理范围 [40, 99]")
            if not (0 <= team.chemistry <= 33):
                errors.append(f"{label}「{team.name}」化学值 {team.chemistry} 超出有效范围 [0, 33]")
            if not (0 <= team.stamina_start <= 100):
                errors.append(f"{label}「{team.name}」体能起点 {team.stamina_start} 超出有效范围 [0, 100]")

        # OVR 调整记录
        for label, team in [("主队", self.home_team), ("客队", self.away_team)]:
            total_adj = sum(a.get("value", 0) for a in team.ovr_adjustments)
            actual_diff = round(team.adjusted_ovr - team.base_ovr, 1)
            if abs(total_adj - actual_diff) > 0.2:
                errors.append(
                    f"{label}「{team.name}」OVR 调整记录总和 ({total_adj}) "
                    f"与实际差异 ({actual_diff}) 不匹配"
                )

        # 维度权重
        weight_sum = sum(d.weight for d in self.dimensions)
        if abs(weight_sum - 1.0) > 0.01:
            errors.append(f"五维权重总和为 {weight_sum:.3f}，应接近 1.0")

        # 维度得分范围
        for d in self.dimensions:
            if not (0 <= d.home_score <= 100):
                errors.append(f"维度「{d.name}」主队得分 {d.home_score} 超出 [0, 100]")
            if not (0 <= d.away_score <= 100):
                errors.append(f"维度「{d.name}」客队得分 {d.away_score} 超出 [0, 100]")

        # 风险因素
        if len(self.risk_factors) < 3:
            errors.append(f"风险因素至少需要 3 个，当前仅有 {len(self.risk_factors)} 个")

        return errors

    def _generate_match_id(self) -> str:
        date_str = datetime.now(timezone.utc).strftime("%Y%m%d")
        h = self.home_team.name.lower().replace(" ", "-")
        a = self.away_team.name.lower().replace(" ", "-")
        return f"{h}_vs_{a}_{date_str}"

    def print_summary(self) -> None:
        """打印统一预测摘要（v2.0 含天气 + 竞彩）。"""
        _safe_print("=" * 60)
        _safe_print(f"  FC26 Unified Prediction v2.0")
        _safe_print(f"  {self.home_team.name} vs {self.away_team.name}")
        _safe_print("=" * 60)
        _safe_print(f"  Home: {self.home_team.name} "
                    f"(base OVR {self.home_team.base_ovr:.1f} -> "
                    f"adjusted {self.home_team.adjusted_ovr:.1f})")
        _safe_print(f"  Away: {self.away_team.name} "
                    f"(base OVR {self.away_team.base_ovr:.1f} -> "
                    f"adjusted {self.away_team.adjusted_ovr:.1f})")
        if self.weather_analysis is not None and self.weather_analysis.wis > 0:
            wa = self.weather_analysis
            _safe_print(f"  🌦️  WIS: {wa.wis:.1f} ({wa.wis_level}) | 平局倾向: ×{wa.draw_mod:.2f} | 进球修正: ×{wa.goal_mod:.2f}")
        if self.jingcai_analysis is not None and self.jingcai_analysis.available:
            ja = self.jingcai_analysis
            _safe_print(f"  🎲 JMSI: {ja.jmsi['total']:.0f}/100 ({ja.jmsi['level']}) | 竞彩权重: {ja.adjustment['jingcai_weight']:.0%}")
        _safe_print("-" * 60)
        _safe_print(f"  [H] {self.home_team.name} Win: {self.prediction.home_win:.1%}")
        _safe_print(f"  [D] Draw:               {self.prediction.draw:.1%}")
        _safe_print(f"  [A] {self.away_team.name} Win: {self.prediction.away_win:.1%}")
        _safe_print("-" * 60)
        _safe_print(f"  Expected Goals: {self.prediction.expected_goals:.2f}")
        _safe_print(f"  Match Tempo:    {self.prediction.match_tempo}")
        _safe_print(f"  Confidence:     {self.confidence_level}")
        if self.upset_analysis is not None:
            ua = self.upset_analysis
            _safe_print("-" * 60)
            _safe_print(f"  [!] Upset Risk Index (URI): {ua.uri:.1f} -> {ua.uri_level}")
            _safe_print(f"  [!] Favorite ({ua.favorite_name}): {ua.orig_fav:.1%} -> {ua.adj_fav:.1%}")
            _safe_print(f"  [!] Upset Probability Range: {ua.uri_range[0]:.0%}-{ua.uri_range[1]:.0%}")
        _safe_print("=" * 60)


# ============================================================================
# 快速构建函数
# ============================================================================

def create_unified_prediction(
    home_name: str,
    away_name: str,
    home_base_ovr: float,
    away_base_ovr: float,
    home_adj_ovr: float,
    away_adj_ovr: float,
    home_ovr_adjustments: list[dict],
    away_ovr_adjustments: list[dict],
    home_chem: int,
    away_chem: int,
    home_morale: str,
    away_morale: str,
    home_stamina: float,
    away_stamina: float,
    home_changers: list[dict],
    away_changers: list[dict],
    home_prob: float,
    draw_prob: float,
    away_prob: float,
    expected_goals: float = 2.5,
    home_formation: str = "4-3-3 Holding",
    away_formation: str = "4-4-2 Flat",
    match_tempo: str = "中等节奏",
    confidence_level: str = "Medium",
    # --- v1.0 参数 ---
    home_gk_ovr: float = 0.0,
    away_gk_ovr: float = 0.0,
    home_gk_save_pct: float = 0.0,
    away_gk_save_pct: float = 0.0,
    tournament_stage: str = "normal",
    competition_format: str = "standard",
    home_age_decline: float = 0.0,
    away_age_decline: float = 0.0,
    # --- v2.0 新增参数 ---
    # 天气参数
    home_weather_mod: Optional[dict] = None,  # {"PAC":0,"DRI":0,"PAS":0,"SHO":0,"PHY":0}
    away_weather_mod: Optional[dict] = None,
    wis: float = 0.0,
    wis_level: str = "Low",
    weather_asymmetry: str = "",
    weather_draw_mod: float = 1.0,
    weather_goal_mod: float = 1.0,
    weather_tactical_recs: Optional[list] = None,
    # 竞彩参数
    jingcai_available: bool = False,
    spf_odds: Optional[dict] = None,  # {"home":0.0,"draw":0.0,"away":0.0}
    jingcai_payout: float = 0.0,
    jingcai_implied: Optional[dict] = None,  # {"home":0.0,"draw":0.0,"away":0.0}
    jingcai_deviation: Optional[dict] = None,
    handicap_line: float = 0.0,
    handicap_favorite: str = "",
    handicap_odds_fav: float = 0.0,
    handicap_odds_udog: float = 0.0,
    jmsi_total: float = 0.0,
    jmsi_level: str = "",
    jmsi_consensus: float = 0.0,
    jmsi_deviation_score: float = 0.0,
    jingcai_trust: float = 0.0,
    # URI v2.0 新增因子
    wrf: float = 0.0,  # Weather Risk Factor
    jdf: float = 0.0,  # Jingcai Divergence Factor
) -> UnifiedPrediction:
    """
    快速构建统一预测报告（v2.0 — 天气 + 竞彩融合）。

    适用于已通过 Phase 2 完成所有参数映射、Phase 3 完成引擎推演后的场景。
    v2.0 新增天气属性修正矩阵、竞彩市场信号融合、升级版 URI 六因子公式。
    """

    home_team = TeamData(
        name=home_name,
        formation=home_formation,
        base_ovr=home_base_ovr,
        adjusted_ovr=home_adj_ovr,
        ovr_adjustments=home_ovr_adjustments,
        chemistry=home_chem,
        morale=home_morale,
        stamina_start=home_stamina,
        game_changers=home_changers,
        is_home=True,
        weather_modifiers=home_weather_mod,
    )

    away_team = TeamData(
        name=away_name,
        formation=away_formation,
        base_ovr=away_base_ovr,
        adjusted_ovr=away_adj_ovr,
        ovr_adjustments=away_ovr_adjustments,
        chemistry=away_chem,
        morale=away_morale,
        stamina_start=away_stamina,
        game_changers=away_changers,
        is_home=False,
        weather_modifiers=away_weather_mod,
    )

    data_sources = DataSources(
        recent_form={"home": {}, "away": {}},
        xg_data={"home": {}, "away": {}},
        injuries={"home": {}, "away": {}},
        h2h={},
        schedule={"home": {}, "away": {}},
        fc26_tactics={"home": {}, "away": {}},
        playstyle_matchups={},
        chemistry_breakdown={"home": {}, "away": {}},
        weather_source={"source": "", "forecast_time": "", "venue_location": ""},
        jingcai_source={"source": "", "odds_timestamp": "", "market_type": "SPF+RSPF+Score+Total"},
        tournament_context={"stage": tournament_stage, "format": competition_format, "continental_trend_modifier": 1.0},
    )

    # 使用概率反推维度得分
    import math
    try:
        gap = math.log(max(home_prob, 0.01) / max(1 - home_prob, 0.01)) * 10
    except (ValueError, ZeroDivisionError):
        gap = 0
    gap = max(-40, min(40, gap))

    dimensions = [
        DimensionResult("rating_matchup", 50 + gap * 1.2, 50 - gap * 1.2, 0.30),
        DimensionResult("tactical_counter", 50 + gap * 1.0, 50 - gap * 1.0, 0.25),
        DimensionResult("chemistry_cohesion", 50 + gap * 0.8, 50 - gap * 0.8, 0.20),
        DimensionResult("stamina_fatigue", 50 + gap * 0.6, 50 - gap * 0.6, 0.15),
        DimensionResult("game_changers", 50 + gap * 0.5, 50 - gap * 0.5, 0.10),
    ]

    margin = 0.05
    prediction = Prediction(
        home_win=home_prob,
        draw=draw_prob,
        away_win=away_prob,
        ci_90={
            "home_win": [round(max(0, home_prob - margin), 2), round(min(1, home_prob + margin), 2)],
            "draw": [round(max(0, draw_prob - margin), 2), round(min(1, draw_prob + margin), 2)],
            "away_win": [round(max(0, away_prob - margin), 2), round(min(1, away_prob + margin), 2)],
        },
        most_likely_scores=[
            {"score": "1-1", "probability": 0.15},
            {"score": "2-1", "probability": 0.12},
            {"score": "1-0", "probability": 0.10},
        ],
        expected_goals=expected_goals,
        match_tempo=match_tempo,
        key_battles=[
            {"home_player": f"{home_name} 核心", "away_player": f"{away_name} 核心",
             "analysis": "待详细对位分析后填充"},
        ],
    )

    risk_factors = [
        {"factor": "早期红牌打破人数均衡", "probability": 0.12, "impact": "人数劣势方胜率骤降 30%+"},
        {"factor": "核心球员开场伤退", "probability": 0.05, "impact": "取决于位置不可替代性"},
        {"factor": "点球/VAR 争议判罚", "probability": 0.15, "impact": "关键判罚直接改变比分线"},
        {"factor": "门将超神/超鬼发挥", "probability": 0.10, "impact": "预期失球 +/-1.5"},
        {"factor": "天气极端变化影响技术发挥", "probability": 0.08, "impact": "技术型球队受影响更大"},
        {"factor": "竞彩赔率异常波动（赛前大量资金涌入）", "probability": 0.06, "impact": "可能反映未公开信息"},
    ]

    # ---- v2.0 天气分析 ----
    weather_analysis = WeatherAnalysis(
        venue="",
        weather_impact_score=wis,
        wis_level=wis_level,
        asymmetry_assessment=weather_asymmetry,
        tactical_recommendations=weather_tactical_recs or [],
        draw_inclination_modifier=weather_draw_mod,
        goal_total_modifier=weather_goal_mod,
    )

    # ---- v2.0 竞彩分析 ----
    jingcai_analysis = JingcaiMarketAnalysis(
        odds_available=jingcai_available,
        spf_odds=spf_odds or {"home": 0.0, "draw": 0.0, "away": 0.0},
        payout_rate=jingcai_payout,
        implied_probabilities=jingcai_implied or {"home": 0.0, "draw": 0.0, "away": 0.0},
        fc26_vs_market_deviation=jingcai_deviation or {"home": 0.0, "draw": 0.0, "away": 0.0},
        handicap={
            "line": handicap_line,
            "favorite": handicap_favorite,
            "odds_favorite": handicap_odds_fav,
            "odds_underdog": handicap_odds_udog,
        },
        jmsi={
            "consensus_score": jmsi_consensus,
            "deviation_score": jmsi_deviation_score,
            "total": jmsi_total,
            "level": jmsi_level,
        },
        fc26_final_adjustment={
            "fc26_weight": 0.75,
            "jingcai_weight": 0.25 * jingcai_trust,
            "trust_coefficient": jingcai_trust,
        },
    )

    # ---- v2.0 爆冷分析（六因子 URI） ----
    # 确定热门方和冷门方
    if home_prob >= away_prob:
        fav_name, udog_name = home_name, away_name
        fav_prob = home_prob
        fav_ovr = home_adj_ovr
        udog_ovr = away_adj_ovr
        fav_gk_ovr = home_gk_ovr
        udog_gk_ovr = away_gk_ovr
        fav_gk_save = home_gk_save_pct
        udog_gk_save = away_gk_save_pct
        fav_age = home_age_decline
        udog_age = away_age_decline
    else:
        fav_name, udog_name = away_name, home_name
        fav_prob = away_prob
        fav_ovr = away_adj_ovr
        udog_ovr = home_adj_ovr
        fav_gk_ovr = away_gk_ovr
        udog_gk_ovr = home_gk_ovr
        fav_gk_save = away_gk_save_pct
        udog_gk_save = home_gk_save_pct
        fav_age = away_age_decline
        udog_age = home_age_decline

    ovr_gap = fav_ovr - udog_ovr
    prob_gap = abs(home_prob - away_prob)

    # FVS 估算（含年龄信号）
    fvs = min(70, max(5, ovr_gap * 2.5 + prob_gap * 80))
    if fav_age > 3:
        fvs += 10

    # UTS 估算
    uts = min(60, max(5, (15 - ovr_gap) * 2 if ovr_gap < 15 else 5))

    # GAF 计算
    gk_gap = udog_gk_ovr - fav_gk_ovr
    if gk_gap > 5:
        gaf = 40
    elif gk_gap > 2:
        gaf = 25
    elif gk_gap > -2:
        gaf = 10
    else:
        gaf = 0
    if udog_gk_save > 0.80:
        gaf += 20
    elif udog_gk_save > 0.75:
        gaf += 12
    gaf = min(85, gaf)

    # 环境催化
    env = 0
    if tournament_stage == "world_cup_opening":
        env += 18
    elif tournament_stage == "knockout":
        env += 30
    if competition_format == "wc48":
        env += 12

    # ---- v2.0: URI 六因子公式 ----
    uri = 0.30 * fvs + 0.30 * uts + 0.15 * gaf + 0.10 * wrf + 0.05 * jdf + 0.10 * env

    if uri < 20:
        uri_level = "Low"
        uri_range = (0.05, 0.10)
    elif uri < 35:
        uri_level = "Medium"
        uri_range = (0.10, 0.18)
    elif uri < 50:
        uri_level = "High"
        uri_range = (0.18, 0.28)
    elif uri < 65:
        uri_level = "Critical"
        uri_range = (0.28, 0.40)
    else:
        uri_level = "Extreme"
        uri_range = (0.40, 0.55)

    adjusted_fav = fav_prob * (1 - uri / 160)

    # ---- v2.0: 爆冷情景（含情景 D） ----
    has_weather_scenario = wis >= 30
    scenarios = [
        {"scenario": "A: 闪电失球+密集防守", "score": "0-1",
         "probability": round(uri_range[0] * (0.30 if has_weather_scenario else 0.35), 3),
         "trigger": f"{udog_name} 开场反击得手，随后 70 分钟密集防守",
         "weight": 0.30 if has_weather_scenario else 0.35},
        {"scenario": "B: 热门红牌+人数劣势", "score": "0-1",
         "probability": round(uri_range[0] * (0.20 if has_weather_scenario else 0.25), 3),
         "trigger": f"{fav_name} 高压失误被罚下一人，等效 OVR 骤降",
         "weight": 0.20 if has_weather_scenario else 0.25},
        {"scenario": "C: 门将超神+高效反击", "score": "1-1",
         "probability": round(uri_range[0] * (0.30 if has_weather_scenario else 0.40), 3),
         "trigger": f"{udog_name} 门将进入超神状态，{fav_name} 久攻不下",
         "weight": 0.30 if has_weather_scenario else 0.40},
    ]
    if has_weather_scenario:
        scenarios.append({
            "scenario": "D: 恶劣天气+技术流失灵", "score": "0-0",
            "probability": round(uri_range[0] * 0.20, 3),
            "trigger": f"WIS={wis:.0f}，{fav_name} 技术优势被天气严重削弱",
            "weight": 0.20,
        })

    upset = UpsetAnalysis(
        favorite_name=fav_name,
        underdog_name=udog_name,
        favorite_vulnerability_score=fvs,
        favorite_vulnerability_signals=[
            {"signal": "OVR 差距", "hit": ovr_gap > 0, "detail": f"双方等效 OVR 差 {ovr_gap:.1f}，热门方纸面占优"},
        ],
        underdog_threat_score=uts,
        underdog_threat_signals=[
            {"signal": "概率差异", "hit": prob_gap > 0.05, "detail": f"胜率差 {prob_gap:.1%}，冷门方有一定爆冷空间"},
        ],
        upset_risk_index=uri,
        upset_risk_level=uri_level,
        upset_probability_range=uri_range,
        original_favorite_win=fav_prob,
        adjusted_favorite_win=round(adjusted_fav, 4),
        upset_scenarios=scenarios,
        goalkeeper_asymmetry_factor=gaf,
        weather_risk_factor=wrf,
        jingcai_divergence_factor=jdf,
        tournament_context={
            "stage": tournament_stage,
            "format": competition_format,
            "environmental_catalyst": env,
        },
        age_decline_signals=[
            {"team": fav_name, "age_decline_penalty": fav_age, "hit": fav_age > 3},
            {"team": udog_name, "age_decline_penalty": udog_age, "hit": udog_age > 3},
        ] if (fav_age > 3 or udog_age > 3) else [],
    )

    return UnifiedPrediction(
        home_team=home_team,
        away_team=away_team,
        data_sources=data_sources,
        dimensions=dimensions,
        prediction=prediction,
        risk_factors=risk_factors,
        upset_analysis=upset,
        weather_analysis=weather_analysis,
        jingcai_analysis=jingcai_analysis,
        confidence_level=confidence_level,
    )


# ============================================================================
# 命令行入口
# ============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="FC26 Unified Match Predictor v2.0 — 统一预测 JSON 格式化输出（天气+竞彩融合）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用示例:
  python format_output.py --home "England" --away "Croatia" \\
      --home-base-ovr 83.5 --home-adj-ovr 84.8 --home-chem 30 \\
      --away-base-ovr 82.1 --away-adj-ovr 81.3 --away-chem 24 \\
      --home-prob 0.48 --draw-prob 0.25 --away-prob 0.27 \\
      --expected-goals 2.8 --wis 25 --jmsi-total 65 -o report.json
        """,
    )

    # 球队参数
    parser.add_argument("--home", required=True, help="主队名称")
    parser.add_argument("--away", required=True, help="客队名称")
    parser.add_argument("--home-base-ovr", type=float, required=True, help="主队基准 OVR")
    parser.add_argument("--away-base-ovr", type=float, required=True, help="客队基准 OVR")
    parser.add_argument("--home-adj-ovr", type=float, required=True, help="主队修正后等效 OVR")
    parser.add_argument("--away-adj-ovr", type=float, required=True, help="客队修正后等效 OVR")
    parser.add_argument("--home-chem", type=int, required=True, help="主队化学值 (0-33)")
    parser.add_argument("--away-chem", type=int, required=True, help="客队化学值 (0-33)")
    parser.add_argument("--home-stamina", type=float, default=95.0, help="主队起始体能 (0-100)")
    parser.add_argument("--away-stamina", type=float, default=93.0, help="客队起始体能 (0-100)")
    parser.add_argument("--home-formation", default="4-3-3 Holding", help="主队阵型")
    parser.add_argument("--away-formation", default="4-4-2 Flat", help="客队阵型")

    # 预测参数
    parser.add_argument("--home-prob", type=float, required=True, help="主胜概率")
    parser.add_argument("--draw-prob", type=float, required=True, help="平局概率")
    parser.add_argument("--away-prob", type=float, required=True, help="客胜概率")
    parser.add_argument("--expected-goals", type=float, default=2.5, help="预期总进球")

    # v2.0 天气参数
    parser.add_argument("--wis", type=float, default=0.0, help="天气影响指数 (WIS, 0-100+)")
    parser.add_argument("--wis-level", default="Low", help="WIS 等级 (Low/Medium/High/Critical/Extreme)")
    parser.add_argument("--weather-draw-mod", type=float, default=1.0, help="天气平局倾向修正")
    parser.add_argument("--weather-goal-mod", type=float, default=1.0, help="天气总进球修正")
    parser.add_argument("--wrf", type=float, default=0.0, help="天气风险因子 (WRF, 0-100)")

    # v2.0 竞彩参数
    parser.add_argument("--jingcai-available", action="store_true", help="竞彩数据可用")
    parser.add_argument("--spf-home", type=float, default=0.0, help="竞彩主胜赔率")
    parser.add_argument("--spf-draw", type=float, default=0.0, help="竞彩平局赔率")
    parser.add_argument("--spf-away", type=float, default=0.0, help="竞彩客胜赔率")
    parser.add_argument("--jingcai-payout", type=float, default=0.0, help="竞彩返奖率")
    parser.add_argument("--jmsi-total", type=float, default=0.0, help="JMSI 总分 (0-100)")
    parser.add_argument("--jmsi-level", default="", help="JMSI 等级")
    parser.add_argument("--jmsi-consensus", type=float, default=0.0, help="JMSI 共识度得分")
    parser.add_argument("--jmsi-dev", type=float, default=0.0, help="JMSI 偏差得分")
    parser.add_argument("--jingcai-trust", type=float, default=0.0, help="竞彩信任系数")
    parser.add_argument("--jdf", type=float, default=0.0, help="竞彩分歧因子 (JDF, 0-100)")

    # v2.0 赛事/年龄参数
    parser.add_argument("--tournament-stage", default="normal", help="赛事阶段")
    parser.add_argument("--competition-format", default="standard", help="赛事赛制")

    # 输出参数
    parser.add_argument("--output", "-o", default=None, help="输出 JSON 文件路径")
    parser.add_argument("--compact", action="store_true", help="紧凑 JSON 输出")

    args = parser.parse_args()

    # 概率归一化
    probs = [args.home_prob, args.draw_prob, args.away_prob]
    prob_sum = sum(probs)
    if abs(prob_sum - 1.0) > 0.01:
        _safe_print(f"[WARN] 概率总和为 {prob_sum:.3f}，将自动归一化", file=sys.stderr)
        probs = [p / prob_sum for p in probs]
    home_prob, draw_prob, away_prob = probs

    # v2.0 竞彩隐含概率计算（若赔率可用）
    jingcai_implied = {"home": 0.0, "draw": 0.0, "away": 0.0}
    jingcai_deviation = {"home": 0.0, "draw": 0.0, "away": 0.0}
    if args.jingcai_available and args.spf_home > 0:
        spf = {"home": args.spf_home, "draw": args.spf_draw, "away": args.spf_away}
        if args.jingcai_payout <= 0:
            args.jingcai_payout = 1.0 / (1/args.spf_home + 1/args.spf_draw + 1/args.spf_away) if all(v > 0 for v in [args.spf_home, args.spf_draw, args.spf_away]) else 0.88
        for key in ["home", "draw", "away"]:
            raw_imp = 1.0 / spf[key] if spf[key] > 0 else 0.0
            jingcai_implied[key] = raw_imp * args.jingcai_payout
        jingcai_deviation = {
            "home": round(home_prob - jingcai_implied["home"], 4),
            "draw": round(draw_prob - jingcai_implied["draw"], 4),
            "away": round(away_prob - jingcai_implied["away"], 4),
        }

    # 构建统一预测
    pred = create_unified_prediction(
        home_name=args.home, away_name=args.away,
        home_base_ovr=args.home_base_ovr, away_base_ovr=args.away_base_ovr,
        home_adj_ovr=args.home_adj_ovr, away_adj_ovr=args.away_adj_ovr,
        home_ovr_adjustments=[{"reason": "形态修正", "value": round(args.home_adj_ovr - args.home_base_ovr, 1)}],
        away_ovr_adjustments=[{"reason": "形态修正", "value": round(args.away_adj_ovr - args.away_base_ovr, 1)}],
        home_chem=args.home_chem, away_chem=args.away_chem,
        home_morale="High", away_morale="Neutral",
        home_stamina=args.home_stamina, away_stamina=args.away_stamina,
        home_changers=[], away_changers=[],
        home_prob=home_prob, draw_prob=draw_prob, away_prob=away_prob,
        expected_goals=args.expected_goals,
        home_formation=args.home_formation, away_formation=args.away_formation,
        tournament_stage=args.tournament_stage,
        competition_format=args.competition_format,
        # v2.0 天气
        wis=args.wis, wis_level=args.wis_level,
        weather_draw_mod=args.weather_draw_mod,
        weather_goal_mod=args.weather_goal_mod,
        wrf=args.wrf,
        # v2.0 竞彩
        jingcai_available=args.jingcai_available,
        spf_odds={"home": args.spf_home, "draw": args.spf_draw, "away": args.spf_away},
        jingcai_payout=args.jingcai_payout,
        jingcai_implied=jingcai_implied,
        jingcai_deviation=jingcai_deviation,
        jmsi_total=args.jmsi_total, jmsi_level=args.jmsi_level,
        jmsi_consensus=args.jmsi_consensus, jmsi_deviation_score=args.jmsi_dev,
        jingcai_trust=args.jingcai_trust,
        jdf=args.jdf,
    )

    indent = 0 if args.compact else 2
    json_str = pred.to_json(indent=indent)

    if args.output:
        pred.save(args.output, indent=indent)
        pred.print_summary()
    else:
        pred.print_summary()
        _safe_print("\n--- JSON Output ---")
        _safe_print(json_str)

    errors = pred.validate()
    if errors:
        _safe_print(f"\n[WARN] 验证发现 {len(errors)} 个问题:", file=sys.stderr)
        for e in errors:
            _safe_print(f"  - {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
