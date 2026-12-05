import numpy as np
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_squared_error
import joblib
import os
import sys

# Ensure src is in root path
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from src.utils.config import CACHE_DIR

class CostPredictor:
    """
    ML Model to predict traversing cost/energy for a given edge based on features.
    Features: [distance, wind_speed, current_risk_score, battery_level]
    Target: [energy_consumed]
    """
    def __init__(self, model_path=None):
        if model_path is None:
            self.model_path = os.path.join(CACHE_DIR, "cost_model.pkl")
        else:
            self.model_path = model_path
            
        self.model = RandomForestRegressor(n_estimators=100, random_state=42)
        self.is_trained = False

    def generate_dummy_data(self, num_samples=1000):
        """
        Generates synthetic data for training.
        """
        print("Generating synthetic training data...")
        # Features
        distance = np.random.uniform(10, 500, num_samples) # meters
        wind_speed = np.random.uniform(0, 15, num_samples) # m/s (headwind)
        risk_score = np.random.uniform(1.0, 5.0, num_samples) # heuristic
        battery_level = np.random.uniform(10, 100, num_samples) # %
        
        X = np.column_stack((distance, wind_speed, risk_score, battery_level))
        
        # Target: Energy Consumed (simplified physics model + noise)
        # Energy ~ Distance * (1 + 0.1*Wind^2) * Risk_Factor
        # Actually risk doesn't consume energy directly but we model "cost" which includes risk
        # Let's say we are predicting "Weighted Cost"
        y = distance * (1 + 0.05 * wind_speed**2) + (risk_score * 10) + np.random.normal(0, 5, num_samples)
        
        return X, y

    def train(self):
        """
        Trains the model on dummy data and saves it.
        """
        X, y = self.generate_dummy_data()
        X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)
        
        print("Training Random Forest Regressor...")
        self.model.fit(X_train, y_train)
        self.is_trained = True
        
        score = self.model.score(X_test, y_test)
        mse = mean_squared_error(y_test, self.model.predict(X_test))
        rmse = np.sqrt(mse)
        print(f"Model Trained. R^2: {score:.4f}, RMSE: {rmse:.4f}")
        
        joblib.dump(self.model, self.model_path)
        print(f"Model saved to {self.model_path}")

    def load(self):
        if os.path.exists(self.model_path):
            self.model = joblib.load(self.model_path)
            self.is_trained = True
            print("Model loaded from disk.")
        else:
            print("Model not found. Please train first.")

    def predict(self, features):
        """
        features: list or np.array of [distance, wind_speed, risk_score, battery_level]
        """
        if not self.is_trained:
            self.load()
            
        if not self.is_trained:
            raise Exception("Model not trained!")
            
        return self.model.predict(np.array(features).reshape(1, -1))[0]

    def predict_route_cost(self, path, graph, telemetry_state):
        """
        Predicts total cost of a route path using current telemetry state.
        """
        if not path or len(path) < 2: return 0.0
        total_cost = 0.0
        wind = getattr(telemetry_state, 'wind_speed', 0.0)
        battery = telemetry_state.battery_remaining
        for i in range(len(path)-1):
            u, v = path[i], path[i+1]
            if graph.has_edge(u, v):
                data = graph.get_edge_data(u, v)
                if isinstance(data, dict):
                    data = data[min(data.keys())]
                dist = data.get("length", 10.0)
                risk = data.get("risk_score", 1.0)
            else:
                dist = 10.0; risk = 1.0
            
            feats = [dist, wind, risk, battery]
            total_cost += self.predict(feats)
        return total_cost

if __name__ == "__main__":
    predictor = CostPredictor()
    predictor.train()
    
    # Test prediction
    sample = [100, 5, 1.5, 80]
    pred = predictor.predict(sample)
    print(f"Predicted Cost for {sample}: {pred:.2f}")
