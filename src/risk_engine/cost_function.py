class CostFunction:
    """
    Defines the multi-objective cost function.
    """
    @staticmethod
    def calculate_cost(distance, risk_score, cost_per_unit_dist=1.0, risk_weight=10.0):
        """
        Calculates the weighted cost of an edge.
        
        Args:
            distance (float): Length of the edge.
            risk_score (float): Risk multiplier (e.g. 1.0 = normal, 2.0 = high).
            cost_per_unit_dist (float): Base cost per unit distance.
            risk_weight (float): Weighting factor for the risk component.
            
        Returns:
            float: Total cost of traversing the edge.
        """
        # Linear combination: Cost = (Distance * Cost_Unit) + (Distance * Risk_Score * Risk_Weight)
        # This penalizes long paths and risky paths.
        
        # 1. Base traversal cost
        traversal_cost = distance * cost_per_unit_dist
        
        # 2. Risk penalty (scaled by distance so longer risky roads are worse than short ones)
        # We subtract 1.0 from risk_score assuming baseline is 1.0, so only excess risk is penalized
        excess_risk = max(0, risk_score - 1.0)
        risk_penalty = distance * excess_risk * risk_weight
        
        return traversal_cost + risk_penalty
