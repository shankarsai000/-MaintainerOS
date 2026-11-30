"""Module F: Variational Autoencoder (VAE) multivariate time-series anomaly detector."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass
class VAEResult:
    weights: dict[str, np.ndarray]
    mean: np.ndarray
    std: np.ndarray
    threshold: float
    train_losses: list[float]
    reconstruction_errors: np.ndarray


class TabularVAE:
    """
    Lightweight, deterministic NumPy Variational Autoencoder (MLP encoder -> reparameterization -> MLP decoder)
    trained with Adam optimizer on ELBO (MSE reconstruction + KL divergence).
    """

    def __init__(
        self,
        input_dim: int,
        hidden_dim: int = 12,
        latent_dim: int = 4,
        seed: int = 42,
    ) -> None:
        rng = np.random.default_rng(seed)
        self.input_dim = input_dim
        self.hidden_dim = hidden_dim
        self.latent_dim = latent_dim
        scale1 = np.sqrt(2.0 / input_dim)
        scale2 = np.sqrt(2.0 / hidden_dim)
        scale3 = np.sqrt(2.0 / latent_dim)

        self.params: dict[str, np.ndarray] = {
            "W_enc": rng.normal(0, scale1, (input_dim, hidden_dim)),
            "b_enc": np.zeros((1, hidden_dim)),
            "W_mu": rng.normal(0, scale2, (hidden_dim, latent_dim)),
            "b_mu": np.zeros((1, latent_dim)),
            "W_logvar": rng.normal(0, scale2 * 0.1, (hidden_dim, latent_dim)),
            "b_logvar": np.zeros((1, latent_dim)),
            "W_dec1": rng.normal(0, scale3, (latent_dim, hidden_dim)),
            "b_dec1": np.zeros((1, hidden_dim)),
            "W_dec2": rng.normal(0, scale2, (hidden_dim, input_dim)),
            "b_dec2": np.zeros((1, input_dim)),
        }
        self.mean = np.zeros((1, input_dim))
        self.std = np.ones((1, input_dim))
        self.threshold = 1.0
        self._rng = rng

    @staticmethod
    def _tanh(x: np.ndarray) -> np.ndarray:
        return np.tanh(x)

    def _forward(
        self, x_norm: np.ndarray, deterministic: bool = False
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict[str, np.ndarray]]:
        h_enc = self._tanh(x_norm @ self.params["W_enc"] + self.params["b_enc"])
        mu = h_enc @ self.params["W_mu"] + self.params["b_mu"]
        logvar = np.clip(h_enc @ self.params["W_logvar"] + self.params["b_logvar"], -6.0, 4.0)
        std = np.exp(0.5 * logvar)
        eps = np.zeros_like(std) if deterministic else self._rng.normal(0, 1.0, size=std.shape)
        z = mu + eps * std
        h_dec = self._tanh(z @ self.params["W_dec1"] + self.params["b_dec1"])
        recon = h_dec @ self.params["W_dec2"] + self.params["b_dec2"]
        cache = {"x": x_norm, "h_enc": h_enc, "mu": mu, "logvar": logvar, "std": std, "eps": eps, "z": z, "h_dec": h_dec, "recon": recon}
        return recon, mu, logvar, cache

    def fit(
        self,
        x: np.ndarray,
        *,
        epochs: int = 40,
        lr: float = 0.01,
        beta_kl: float = 0.05,
        quantile_threshold: float = 0.90,
    ) -> dict[str, Any]:
        self.mean = np.mean(x, axis=0, keepdims=True)
        self.std = np.where(np.std(x, axis=0, keepdims=True) > 1e-6, np.std(x, axis=0, keepdims=True), 1.0)
        x_norm = (x - self.mean) / self.std
        n = float(max(1, x_norm.shape[0]))

        m = {k: np.zeros_like(v) for k, v in self.params.items()}
        v = {k: np.zeros_like(v) for k, v in self.params.items()}
        beta1, beta2, eps_adam = 0.9, 0.999, 1e-8
        losses: list[float] = []

        for step in range(1, epochs + 1):
            recon, mu, logvar, cache = self._forward(x_norm, deterministic=False)
            diff = recon - x_norm
            recon_loss = float(np.mean(np.sum(diff ** 2, axis=1)))
            kl_loss = float(-0.5 * np.mean(np.sum(1 + logvar - mu ** 2 - np.exp(logvar), axis=1)))
            total_loss = recon_loss + beta_kl * kl_loss
            losses.append(round(total_loss, 5))

            # Backpropagation through decoder -> reparameterization -> encoder
            d_recon = (2.0 / n) * diff
            d_W_dec2 = cache["h_dec"].T @ d_recon
            d_b_dec2 = np.sum(d_recon, axis=0, keepdims=True)
            d_h_dec = d_recon @ self.params["W_dec2"].T
            d_z_pre = d_h_dec * (1.0 - cache["h_dec"] ** 2)
            d_W_dec1 = cache["z"].T @ d_z_pre
            d_b_dec1 = np.sum(d_z_pre, axis=0, keepdims=True)
            d_z = d_z_pre @ self.params["W_dec1"].T

            d_mu = d_z + (beta_kl / n) * mu
            d_logvar = (
                d_z * cache["eps"] * 0.5 * cache["std"]
                + (beta_kl / n) * 0.5 * (np.exp(logvar) - 1.0)
            )

            d_W_mu = cache["h_enc"].T @ d_mu
            d_b_mu = np.sum(d_mu, axis=0, keepdims=True)
            d_W_logvar = cache["h_enc"].T @ d_logvar
            d_b_logvar = np.sum(d_logvar, axis=0, keepdims=True)

            d_h_enc = d_mu @ self.params["W_mu"].T + d_logvar @ self.params["W_logvar"].T
            d_enc_pre = d_h_enc * (1.0 - cache["h_enc"] ** 2)
            d_W_enc = x_norm.T @ d_enc_pre
            d_b_enc = np.sum(d_enc_pre, axis=0, keepdims=True)

            grads = {
                "W_enc": d_W_enc,
                "b_enc": d_b_enc,
                "W_mu": d_W_mu,
                "b_mu": d_b_mu,
                "W_logvar": d_W_logvar,
                "b_logvar": d_b_logvar,
                "W_dec1": d_W_dec1,
                "b_dec1": d_b_dec1,
                "W_dec2": d_W_dec2,
                "b_dec2": d_b_dec2,
            }

            for k, g in grads.items():
                g_clipped = np.clip(g, -5.0, 5.0)
                m[k] = beta1 * m[k] + (1.0 - beta1) * g_clipped
                v[k] = beta2 * v[k] + (1.0 - beta2) * (g_clipped ** 2)
                m_hat = m[k] / (1.0 - beta1 ** step)
                v_hat = v[k] / (1.0 - beta2 ** step)
                self.params[k] -= lr * m_hat / (np.sqrt(v_hat) + eps_adam)

        scores = self.score_samples(x)
        self.threshold = float(np.quantile(scores, quantile_threshold)) if len(scores) > 0 else 1.0
        return {
            "initial_elbo": losses[0] if losses else 0.0,
            "final_elbo": losses[-1] if losses else 0.0,
            "threshold": round(self.threshold, 4),
            "loss_history": losses,
        }

    def score_samples(self, x: np.ndarray) -> np.ndarray:
        x_norm = (x - self.mean) / self.std
        recon, mu, logvar, _ = self._forward(x_norm, deterministic=True)
        mse = np.mean((recon - x_norm) ** 2, axis=1)
        kl = -0.5 * np.mean(1.0 + logvar - mu ** 2 - np.exp(logvar), axis=1)
        return mse + 0.05 * kl
