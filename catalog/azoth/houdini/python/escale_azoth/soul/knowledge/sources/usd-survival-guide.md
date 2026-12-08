# VFX USD Survival Guide - where to read what

A map of the *VFX USD Survival Guide* by Luca Scheller (Apache License 2.0),
a book on USD written for pipeline and technical artists. Use it for USD
concepts and for how productions use them; check what Houdini itself does
against SideFX's documentation.

This note holds no text of the guide: only its chapters and their addresses.
Find the chapter here, then read the page with `web_fetch`.


## Introduction

- 1 Introduction: https://lucascheller.github.io/VFX-UsdSurvivalGuide/index.html
- 1.1 Motivation: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/introduction/motivation.html
- 1.2 Guide Structure: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/introduction/structure.html

## USD essentials

- 2 USD Essentials: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/overview.html
- 2.1 API Overview: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/api.html
- 2.2 Basic Building Blocks of USD: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/elements/overview.html
- 2.2.1 Paths: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/elements/path.html
- 2.2.2 Data Containers (Prims & Properties): https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/elements/data_container.html
- 2.2.2.1 Prims: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/elements/prim.html
- 2.2.2.2 Properties (Attributes/Relationships): https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/elements/property.html
- 2.2.3 Data Types/Roles: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/elements/data_type.html
- 2.2.4 Schemas: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/elements/schemas.html
- 2.2.5 Metadata: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/elements/metadata.html
- 2.2.6 Layers & Stages: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/elements/layer.html
- 2.2.7 Loading/Traversing Data: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/elements/loading_mechanisms.html
- 2.2.8 Animation/Time Varying Data: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/elements/animation.html
- 2.2.9 Materials: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/elements/materials.html
- 2.2.10 Transforms: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/elements/transform.html
- 2.2.11 Collections: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/elements/collection.html
- 2.2.12 Notices/Event Listeners: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/elements/notice.html
- 2.2.13 Standalone Utilities: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/elements/standalone_utilities.html
- 2.3 Composition (Combining layers): https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/composition/overview.html
- 2.3.1 Composition Fundamentals: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/composition/fundamentals.html
- 2.3.2 Composition Arcs: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/composition/arcs.html
- 2.3.3 Composition Strength Ordering (LIVRPS): https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/composition/livrps.html
- 2.3.4 List Editable Ops: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/composition/listeditableops.html
- 2.3.5 Inspecting Composition (PCP): https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/composition/pcp.html
- 2.4 Plugin System: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/plugins/overview.html
- 2.4.1 Kinds: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/plugins/kind.html
- 2.4.2 Metadata (plugin): https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/plugins/metadata.html
- 2.4.3 Schemas (plugin): https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/plugins/schemas.html
- 2.4.4 Asset Resolver: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/plugins/assetresolver.html
- 2.5 Debugging & Performance Profiling: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/profiling/overview.html
- 2.5.1 Debugging: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/profiling/debug.html
- 2.5.2 Performance Profiling: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/profiling/profiling.html
- 2.6 Vocabulary Cheatsheet: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/glossary.html
- 2.7 Resources: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/core/resources.html

## USD in production

- 3 USD in Production: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/production/overview.html
- 3.1 Production Checklist before you start a USD pipeline: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/production/prerequisites.html
- 3.2 A practical guide to composition: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/production/composition.html
- 3.3 Common schemas for production: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/production/schemas.html
- 3.4 Stage API Query Caches: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/production/caches/overview.html
- 3.4.1 Xforms (cache): https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/production/caches/xform.html
- 3.4.2 Bounding Box: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/production/caches/boundingbox.html
- 3.4.3 Attribute / Inherited Primvars: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/production/caches/attribute.html
- 3.4.4 Material Binding: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/production/caches/materialbinding.html
- 3.4.5 Collection Membership: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/production/caches/collection.html
- 3.4.6 Composition (cache): https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/production/caches/composition.html
- 3.5 Advanced Concepts: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/production/concepts.html
- 3.6 FAQ: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/production/faq.html

## USD in Houdini

- 4 USD in Houdini: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/dcc/houdini/overview.html
- 4.1 General Approach: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/dcc/houdini/approach.html
- 4.2 Creating efficient LOPs HDAs: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/dcc/houdini/hda/overview.html
- 4.3 Geometry IO / FX: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/dcc/houdini/fx/overview.html
- 4.3.1 Particles: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/dcc/houdini/fx/particles.html
- 4.3.2 Point Instancers (Copy To Points): https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/dcc/houdini/fx/pointinstancers.html
- 4.3.3 RBD (Rigid Body Dynamics): https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/dcc/houdini/fx/rbd.html
- 4.3.4 Frustum Culling: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/dcc/houdini/fx/frustumCulling.html
- 4.3.5 Motion Blur (deforming, xforms, velocity, acceleration): https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/dcc/houdini/fx/motionblur.html
- 4.4 Tips & Tricks: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/dcc/houdini/faq/overview.html
- 4.5 Performance Optimizations: https://lucascheller.github.io/VFX-UsdSurvivalGuide/pages/dcc/houdini/performance/overview.html

## Words to search this note with

prim, property, attribute, relationship, primvar, schema, kind, metadata, layer, stage,
sublayer, reference, payload, variant, inherit, specialize, composition arcs, LIVRPS,
list editable ops, asset resolver, collections, instancing, point instancer, purpose,
time samples, value clips, transforms, xformOp, bounding box, material binding,
stage traversal, Sdf, Usd, Pcp, performance, debugging, LOPs HDA, motion blur, RBD.
